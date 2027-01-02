package io.github.moazemad1.umstieg.rider;

import java.net.URI;
import java.util.List;
import java.util.Locale;

import org.springframework.boot.context.properties.ConfigurationProperties;

@ConfigurationProperties("rider")
public record RiderProperties(String code, Push push, Routes routes) {

    private static final int SHORTEST_CODE = 8;

    public RiderProperties {
        if (code == null || code.length() < SHORTEST_CODE) {
            throw new IllegalArgumentException("rider.code needs at least " + SHORTEST_CODE + " characters");
        }
    }

    public record Routes(String url, String agent, int perDay, int keptForAlerts, int perPhone) {
    }

    public record Push(String publicKey, String privateKey, String contact, List<String> services) {

        boolean allows(URI endpoint) {
            return endpoint.getRawAuthority() != null && endpoint.getRawUserInfo() == null
                    && services.stream().anyMatch(service -> matches(service, endpoint));
        }

        private static boolean matches(String service, URI endpoint) {
            int split = service.indexOf("://");
            String host = service.substring(split + 3);
            String authority = endpoint.getRawAuthority().toLowerCase(Locale.ROOT);
            return service.substring(0, split).equalsIgnoreCase(endpoint.getScheme())
                    && (host.startsWith(".") ? authority.endsWith(host) : authority.equals(host));
        }
    }
}
