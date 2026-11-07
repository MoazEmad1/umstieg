package io.github.moazemad1.umstieg.gtfsloader;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import org.junit.jupiter.api.Test;

class ColumnTypeTest {

    @Test
    void timeBecomesSecondsAfterMidnight() {
        assertThat(ColumnType.TIME.convert("08:05:00")).isEqualTo("29100");
        assertThat(ColumnType.TIME.convert("7:00:00")).isEqualTo("25200");
        assertThat(ColumnType.TIME.convert("25:10:00")).isEqualTo("90600");
    }

    @Test
    void rejectsMalformedTimes() {
        assertThatThrownBy(() -> ColumnType.TIME.convert("8:05")).isInstanceOf(IllegalArgumentException.class);
        assertThatThrownBy(() -> ColumnType.TIME.convert("08:60:00")).isInstanceOf(IllegalArgumentException.class);
        assertThatThrownBy(() -> ColumnType.TIME.convert("ab:00:00")).isInstanceOf(IllegalArgumentException.class);
    }

    @Test
    void dateAndBooleanUseGtfsFormat() {
        assertThat(ColumnType.DATE.convert("20271211")).isEqualTo("2027-12-11");
        assertThat(ColumnType.BOOLEAN.convert("1")).isEqualTo("true");
        assertThat(ColumnType.BOOLEAN.convert("0")).isEqualTo("false");
        assertThatThrownBy(() -> ColumnType.BOOLEAN.convert("2")).isInstanceOf(IllegalArgumentException.class);
    }
}
