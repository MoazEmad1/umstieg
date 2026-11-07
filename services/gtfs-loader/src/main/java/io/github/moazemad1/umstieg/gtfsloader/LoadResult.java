package io.github.moazemad1.umstieg.gtfsloader;

import java.util.Map;

public record LoadResult(long feedId, boolean alreadyLoaded, Map<String, Long> rows) {

    static LoadResult alreadyLoaded(long feedId) {
        return new LoadResult(feedId, true, Map.of());
    }
}
