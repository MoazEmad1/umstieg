package io.github.moazemad1.umstieg.timetable;

public enum Mode {
    S_BAHN, U_BAHN, TRAM, BUS, FERRY, REGIONAL;

    static Mode of(int routeType) {
        return switch (routeType) {
            case 109 -> S_BAHN;
            case 400 -> U_BAHN;
            case 900 -> TRAM;
            case 3, 700 -> BUS;
            case 1000 -> FERRY;
            default -> REGIONAL;
        };
    }
}
