package io.github.moazemad1.umstieg.rtpublisher;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.doAnswer;
import static org.mockito.Mockito.mock;

import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.Duration;
import java.util.ArrayList;
import java.util.List;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;

import tools.jackson.databind.json.JsonMapper;

import io.github.moazemad1.umstieg.feedarchive.ArchivedSnapshot;

class FollowRunnerTest {

    @TempDir
    Path root;

    JsonMapper json = JsonMapper.builder().build();
    SnapshotPublisher publisher = mock(SnapshotPublisher.class);
    List<String> published = new ArrayList<>();
    Path source;
    Path state;

    @BeforeEach
    void setUp() {
        source = root.resolve("raw/production");
        state = root.resolve("state/last-published");
        doAnswer(call -> {
            published.add(call.<ArchivedSnapshot>getArgument(0).name());
            return new SnapshotPublisher.Result(0, 0);
        }).when(publisher).publish(any());
    }

    @Test
    void publishesWhatIsOnDiskInOrderThenOnlyNewSnapshots() throws IOException {
        write("2026/12/17", "000100");
        write("2026/12/16", "235900");
        write("2026/12/17", "000000");
        Files.writeString(source.resolve("2026/12/17/000200.json.tmp"), "{");
        FollowRunner runner = runner();

        assertThat(runner.pollOnce()).isEqualTo(3);
        assertThat(published).containsExactly(
                "production/2026/12/16/235900", "production/2026/12/17/000000", "production/2026/12/17/000100");
        assertThat(runner.pollOnce()).isZero();

        write("2026/12/17", "000200");
        assertThat(runner.pollOnce()).isEqualTo(1);
        assertThat(published).last().isEqualTo("production/2026/12/17/000200");
        assertThat(runner.lastPublished()).isEqualTo("production/2026/12/17/000200");
    }

    @Test
    void resumesAfterTheLastPublishedSnapshotOnRestart() throws IOException {
        write("2026/12/17", "000000");
        runner().pollOnce();
        write("2026/12/17", "000100");
        published.clear();

        assertThat(runner().pollOnce()).isEqualTo(1);
        assertThat(published).containsExactly("production/2026/12/17/000100");
    }

    @Test
    void waitsForTheSidecarBeforePublishing() throws IOException {
        write("2026/12/17", "000000");
        Path day = source.resolve("2026/12/17");
        Files.copy(day.resolve("000000.pb.gz"), day.resolve("000100.pb.gz"));
        FollowRunner runner = runner();

        assertThat(runner.pollOnce()).isEqualTo(1);
        write("2026/12/17", "000100");
        assertThat(runner.pollOnce()).isEqualTo(1);
        assertThat(published).containsExactly("production/2026/12/17/000000", "production/2026/12/17/000100");
    }

    @Test
    void keepsASecondFetchInTheSameSecondAfterTheFirst() throws IOException {
        write("2026/12/17", "000000");
        write("2026/12/17", "000000-2");

        runner().pollOnce();

        assertThat(published).containsExactly("production/2026/12/17/000000", "production/2026/12/17/000000-2");
    }

    @Test
    void skipsDaysThatThePackJobHasRemoved() throws IOException {
        write("2026/12/16", "235900");
        write("2026/12/17", "000000");
        FollowRunner runner = runner();
        runner.pollOnce();
        deleteTree(source.resolve("2026/12/16"));
        write("2026/12/17", "000100");

        assertThat(runner.pollOnce()).isEqualTo(1);
    }

    @Test
    void retriesASnapshotWhosePublishFailed() throws IOException {
        write("2026/12/17", "000000");
        write("2026/12/17", "000100");
        doAnswer(call -> {
            ArchivedSnapshot snapshot = call.getArgument(0);
            if (snapshot.name().endsWith("000100") && !published.contains("failed once")) {
                published.add("failed once");
                throw new IllegalStateException("broker down");
            }
            published.add(snapshot.name());
            return new SnapshotPublisher.Result(0, 0);
        }).when(publisher).publish(any());
        FollowRunner runner = runner();

        assertThatThrownBy(runner::pollOnce).hasMessage("broker down");
        assertThat(runner.lastPublished()).isEqualTo("production/2026/12/17/000000");
        assertThat(runner.pollOnce()).isEqualTo(1);
        assertThat(published).containsExactly(
                "production/2026/12/17/000000", "failed once", "production/2026/12/17/000100");
    }

    private FollowRunner runner() {
        return new FollowRunner(publisher, new FollowProperties(source, state, Duration.ofSeconds(5)), json);
    }

    private void write(String day, String name) throws IOException {
        String time = name.substring(0, 6);
        String fetchedAt = day.replace('/', '-') + "T" + time.substring(0, 2) + ":" + time.substring(2, 4) + ":"
                + time.substring(4) + "Z";
        Snapshots.writeRaw(source.resolve(day), name, fetchedAt, 200, Snapshots.feed("trip-1"), json);
    }

    private static void deleteTree(Path dir) throws IOException {
        try (var walk = Files.walk(dir)) {
            for (Path p : walk.sorted((a, b) -> b.compareTo(a)).toList()) {
                Files.delete(p);
            }
        }
    }
}
