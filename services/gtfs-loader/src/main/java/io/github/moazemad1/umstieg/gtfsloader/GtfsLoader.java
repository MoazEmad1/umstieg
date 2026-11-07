package io.github.moazemad1.umstieg.gtfsloader;

import static java.nio.charset.StandardCharsets.UTF_8;

import java.io.BufferedWriter;
import java.io.IOException;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.io.OutputStream;
import java.io.OutputStreamWriter;
import java.io.Reader;
import java.io.UncheckedIOException;
import java.io.Writer;
import java.nio.file.Files;
import java.nio.file.Path;
import java.security.DigestInputStream;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.sql.Connection;
import java.sql.SQLException;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.HexFormat;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.stream.Collectors;
import java.util.zip.ZipEntry;
import java.util.zip.ZipFile;
import javax.sql.DataSource;
import org.apache.commons.csv.CSVFormat;
import org.apache.commons.csv.CSVParser;
import org.apache.commons.csv.CSVPrinter;
import org.apache.commons.csv.CSVRecord;
import org.postgresql.PGConnection;
import org.postgresql.copy.PGCopyOutputStream;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.datasource.DataSourceUtils;
import org.springframework.stereotype.Component;
import org.springframework.transaction.support.TransactionTemplate;

@Component
public class GtfsLoader {

    private static final CSVFormat INPUT = CSVFormat.DEFAULT.builder()
            .setHeader()
            .setSkipHeaderRecord(true)
            .setTrim(true)
            .get();

    private static final CSVFormat OUTPUT = CSVFormat.DEFAULT.builder()
            .setNullString("")
            .setRecordSeparator('\n')
            .get();

    private final DataSource dataSource;
    private final JdbcTemplate jdbc;
    private final TransactionTemplate transactions;

    public GtfsLoader(DataSource dataSource, JdbcTemplate jdbc, TransactionTemplate transactions) {
        this.dataSource = dataSource;
        this.jdbc = jdbc;
        this.transactions = transactions;
    }

    public LoadResult load(Path zip) throws IOException {
        String sha256 = sha256(zip);
        List<Long> existing = jdbc.queryForList("SELECT feed_id FROM gtfs_feed WHERE sha256 = ?", Long.class, sha256);
        if (!existing.isEmpty()) {
            return LoadResult.alreadyLoaded(existing.getFirst());
        }
        long size = Files.size(zip);
        return transactions.execute(status -> loadNew(zip, sha256, size));
    }

    private LoadResult loadNew(Path zip, String sha256, long size) {
        long feedId = jdbc.queryForObject(
                "INSERT INTO gtfs_feed (sha256, archive_path, size_bytes) VALUES (?, ?, ?) RETURNING feed_id",
                Long.class, sha256, zip.toString(), size);
        jdbc.execute("CREATE TABLE gtfs_stop_time_" + feedId
                + " PARTITION OF gtfs_stop_time FOR VALUES IN (" + feedId + ")");

        Map<String, Long> rows = new LinkedHashMap<>();
        try (ZipFile zipFile = new ZipFile(zip.toFile())) {
            for (GtfsTable table : GtfsTable.ALL) {
                ZipEntry entry = zipFile.getEntry(table.file());
                if (entry == null) {
                    if (table.required()) {
                        throw new GtfsFormatException(table.file() + " is missing");
                    }
                    continue;
                }
                try (InputStream in = zipFile.getInputStream(entry)) {
                    rows.put(table.table(), copy(feedId, table, in));
                }
            }
        } catch (IOException e) {
            throw new UncheckedIOException(e);
        }
        return new LoadResult(feedId, false, rows);
    }

    private long copy(long feedId, GtfsTable table, InputStream in) throws IOException {
        String columns = table.columns().stream().map(GtfsTable.Column::name).collect(Collectors.joining(", "));
        String sql = "COPY " + table.table() + " (feed_id, " + columns + ") FROM STDIN (FORMAT csv)";
        Connection connection = DataSourceUtils.getConnection(dataSource);
        try (Reader reader = new InputStreamReader(in, UTF_8);
                CSVParser parser = INPUT.parse(reader);
                Writer writer = new BufferedWriter(new OutputStreamWriter(
                        new PGCopyOutputStream(connection.unwrap(PGConnection.class), sql, 1 << 16), UTF_8));
                CSVPrinter printer = new CSVPrinter(writer, OUTPUT)) {
            int[] positions = positions(table, parser.getHeaderNames());
            long count = 0;
            List<Object> values = new ArrayList<>();
            for (CSVRecord record : parser) {
                values.clear();
                values.add(feedId);
                for (int i = 0; i < positions.length; i++) {
                    values.add(value(table, table.columns().get(i), record, positions[i]));
                }
                printer.printRecord(values);
                count++;
            }
            return count;
        } catch (SQLException e) {
            throw new IllegalStateException("COPY into " + table.table() + " failed", e);
        } finally {
            DataSourceUtils.releaseConnection(connection, dataSource);
        }
    }

    private static int[] positions(GtfsTable table, List<String> header) {
        Map<String, Integer> index = new HashMap<>();
        for (int i = 0; i < header.size(); i++) {
            index.put(header.get(i).replace("﻿", ""), i);
        }
        int[] positions = new int[table.columns().size()];
        for (int i = 0; i < positions.length; i++) {
            GtfsTable.Column column = table.columns().get(i);
            Integer position = index.get(column.name());
            if (position == null && column.required()) {
                throw new GtfsFormatException(table.file() + " has no column " + column.name());
            }
            positions[i] = position == null ? -1 : position;
        }
        return positions;
    }

    private static String value(GtfsTable table, GtfsTable.Column column, CSVRecord record, int position) {
        String raw = position < 0 || position >= record.size() ? "" : record.get(position);
        if (raw.isEmpty()) {
            if (column.required()) {
                throw new GtfsFormatException(where(table, record) + ": " + column.name() + " is empty");
            }
            return null;
        }
        try {
            return column.type().convert(raw);
        } catch (RuntimeException e) {
            throw new GtfsFormatException(where(table, record) + ": bad " + column.name() + " '" + raw + "'", e);
        }
    }

    private static String where(GtfsTable table, CSVRecord record) {
        return table.file() + " line " + (record.getRecordNumber() + 1);
    }

    private static String sha256(Path file) throws IOException {
        MessageDigest digest;
        try {
            digest = MessageDigest.getInstance("SHA-256");
        } catch (NoSuchAlgorithmException e) {
            throw new IllegalStateException(e);
        }
        try (InputStream in = new DigestInputStream(Files.newInputStream(file), digest)) {
            in.transferTo(OutputStream.nullOutputStream());
        }
        return HexFormat.of().formatHex(digest.digest());
    }
}
