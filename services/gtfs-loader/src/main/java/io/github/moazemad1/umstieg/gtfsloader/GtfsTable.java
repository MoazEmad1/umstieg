package io.github.moazemad1.umstieg.gtfsloader;

import static io.github.moazemad1.umstieg.gtfsloader.ColumnType.BOOLEAN;
import static io.github.moazemad1.umstieg.gtfsloader.ColumnType.DATE;
import static io.github.moazemad1.umstieg.gtfsloader.ColumnType.DOUBLE;
import static io.github.moazemad1.umstieg.gtfsloader.ColumnType.INTEGER;
import static io.github.moazemad1.umstieg.gtfsloader.ColumnType.TEXT;
import static io.github.moazemad1.umstieg.gtfsloader.ColumnType.TIME;

import java.util.List;

public record GtfsTable(String file, String table, boolean required, List<Column> columns) {

    public record Column(String name, ColumnType type, boolean required) {
    }

    public static final List<GtfsTable> ALL = List.of(
            new GtfsTable("agency.txt", "gtfs_agency", true, List.of(
                    required("agency_id", TEXT),
                    required("agency_name", TEXT),
                    optional("agency_url", TEXT),
                    optional("agency_timezone", TEXT),
                    optional("agency_lang", TEXT),
                    optional("agency_phone", TEXT))),
            new GtfsTable("routes.txt", "gtfs_route", true, List.of(
                    required("route_id", TEXT),
                    optional("agency_id", TEXT),
                    optional("route_short_name", TEXT),
                    optional("route_long_name", TEXT),
                    optional("route_desc", TEXT),
                    required("route_type", INTEGER),
                    optional("route_color", TEXT),
                    optional("route_text_color", TEXT))),
            new GtfsTable("stops.txt", "gtfs_stop", true, List.of(
                    required("stop_id", TEXT),
                    optional("stop_code", TEXT),
                    optional("stop_name", TEXT),
                    optional("stop_desc", TEXT),
                    optional("stop_lat", DOUBLE),
                    optional("stop_lon", DOUBLE),
                    optional("location_type", INTEGER),
                    optional("parent_station", TEXT),
                    optional("wheelchair_boarding", INTEGER),
                    optional("platform_code", TEXT),
                    optional("zone_id", TEXT),
                    optional("level_id", TEXT))),
            new GtfsTable("trips.txt", "gtfs_trip", true, List.of(
                    required("trip_id", TEXT),
                    required("route_id", TEXT),
                    required("service_id", TEXT),
                    optional("trip_headsign", TEXT),
                    optional("trip_short_name", TEXT),
                    optional("direction_id", INTEGER),
                    optional("block_id", TEXT),
                    optional("shape_id", TEXT),
                    optional("wheelchair_accessible", INTEGER),
                    optional("bikes_allowed", INTEGER))),
            new GtfsTable("calendar.txt", "gtfs_calendar", false, List.of(
                    required("service_id", TEXT),
                    required("monday", BOOLEAN),
                    required("tuesday", BOOLEAN),
                    required("wednesday", BOOLEAN),
                    required("thursday", BOOLEAN),
                    required("friday", BOOLEAN),
                    required("saturday", BOOLEAN),
                    required("sunday", BOOLEAN),
                    required("start_date", DATE),
                    required("end_date", DATE))),
            new GtfsTable("calendar_dates.txt", "gtfs_calendar_date", false, List.of(
                    required("service_id", TEXT),
                    required("date", DATE),
                    required("exception_type", INTEGER))),
            new GtfsTable("transfers.txt", "gtfs_transfer", false, List.of(
                    optional("from_stop_id", TEXT),
                    optional("to_stop_id", TEXT),
                    required("transfer_type", INTEGER),
                    optional("min_transfer_time", INTEGER),
                    optional("from_route_id", TEXT),
                    optional("to_route_id", TEXT),
                    optional("from_trip_id", TEXT),
                    optional("to_trip_id", TEXT))),
            new GtfsTable("stop_times.txt", "gtfs_stop_time", true, List.of(
                    required("trip_id", TEXT),
                    required("stop_sequence", INTEGER),
                    required("stop_id", TEXT),
                    optional("arrival_time", TIME),
                    optional("departure_time", TIME),
                    optional("stop_headsign", TEXT),
                    optional("pickup_type", INTEGER),
                    optional("drop_off_type", INTEGER))));

    private static Column required(String name, ColumnType type) {
        return new Column(name, type, true);
    }

    private static Column optional(String name, ColumnType type) {
        return new Column(name, type, false);
    }
}
