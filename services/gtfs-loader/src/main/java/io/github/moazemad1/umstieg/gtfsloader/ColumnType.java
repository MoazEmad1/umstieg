package io.github.moazemad1.umstieg.gtfsloader;

import java.time.LocalDate;
import java.time.format.DateTimeFormatter;

public enum ColumnType {
    TEXT {
        @Override
        String convert(String value) {
            return value;
        }
    },
    INTEGER {
        @Override
        String convert(String value) {
            return String.valueOf(Integer.parseInt(value));
        }
    },
    DOUBLE {
        @Override
        String convert(String value) {
            return String.valueOf(Double.parseDouble(value));
        }
    },
    BOOLEAN {
        @Override
        String convert(String value) {
            return switch (value) {
                case "1" -> "true";
                case "0" -> "false";
                default -> throw new IllegalArgumentException("not 0 or 1: " + value);
            };
        }
    },
    DATE {
        @Override
        String convert(String value) {
            return LocalDate.parse(value, DateTimeFormatter.BASIC_ISO_DATE).toString();
        }
    },
    TIME {
        @Override
        String convert(String value) {
            String[] parts = value.split(":");
            if (parts.length != 3) {
                throw new IllegalArgumentException("not a time: " + value);
            }
            int hours = Integer.parseInt(parts[0]);
            int minutes = Integer.parseInt(parts[1]);
            int seconds = Integer.parseInt(parts[2]);
            if (hours < 0 || minutes < 0 || minutes > 59 || seconds < 0 || seconds > 59) {
                throw new IllegalArgumentException("not a time: " + value);
            }
            return String.valueOf(hours * 3600 + minutes * 60 + seconds);
        }
    };

    abstract String convert(String value);
}
