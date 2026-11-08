package io.github.moazemad1.umstieg.gtfsloader;

import static java.nio.charset.StandardCharsets.UTF_8;

import java.io.IOException;
import java.io.OutputStream;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.zip.ZipEntry;
import java.util.zip.ZipOutputStream;

final class TestFeeds {

    private TestFeeds() {
    }

    static Path zip(Path zip, Map<String, String> files) throws IOException {
        try (OutputStream out = Files.newOutputStream(zip); ZipOutputStream zipOut = new ZipOutputStream(out)) {
            for (Map.Entry<String, String> file : files.entrySet()) {
                zipOut.putNextEntry(new ZipEntry(file.getKey()));
                zipOut.write(file.getValue().getBytes(UTF_8));
                zipOut.closeEntry();
            }
        }
        return zip;
    }

    static Map<String, String> feed() {
        Map<String, String> files = new LinkedHashMap<>();
        files.put("agency.txt", """
                agency_id,agency_name,agency_url,agency_timezone,agency_lang,agency_phone\r
                "1","S-Bahn Berlin GmbH","https://sbahn.berlin","Europe/Berlin","de",""\r
                """);
        files.put("routes.txt", """
                route_id,agency_id,route_short_name,route_long_name,route_type,route_color,route_text_color,route_desc\r
                "r1","1","S7","",109,"","",""\r
                """);
        files.put("stops.txt", """
                stop_id,stop_name,stop_lat,stop_lon,location_type,parent_station,unknown_column\r
                "s1","S Alexanderplatz, Berlin",52.521,13.411,0,"",x\r
                "s2","S Ostkreuz",52.503,13.469,0,"",y\r
                """);
        files.put("trips.txt", """
                route_id,service_id,trip_id,trip_headsign,direction_id\r
                r1,svc1,t1,Ahrensfelde,0\r
                """);
        files.put("calendar.txt", """
                service_id,monday,tuesday,wednesday,thursday,friday,saturday,sunday,start_date,end_date\r
                svc1,1,1,1,1,1,0,0,20261103,20271211\r
                """);
        files.put("calendar_dates.txt", """
                service_id,date,exception_type\r
                svc1,20261225,2\r
                """);
        files.put("transfers.txt", """
                from_stop_id,to_stop_id,transfer_type,min_transfer_time
                s1,s2,2,180
                """);
        files.put("stop_times.txt", """
                trip_id,stop_id,stop_sequence,pickup_type,drop_off_type,stop_headsign,arrival_time,departure_time\r
                t1,s1,0,0,0,,23:58:00,23:59:00\r
                t1,s2,1,0,0,,25:10:00,25:10:30\r
                """);
        return files;
    }
}
