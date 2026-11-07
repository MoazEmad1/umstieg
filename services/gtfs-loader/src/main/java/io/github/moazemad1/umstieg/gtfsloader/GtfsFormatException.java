package io.github.moazemad1.umstieg.gtfsloader;

public class GtfsFormatException extends RuntimeException {

    private static final long serialVersionUID = 1L;

    public GtfsFormatException(String message) {
        super(message);
    }

    public GtfsFormatException(String message, Throwable cause) {
        super(message, cause);
    }
}
