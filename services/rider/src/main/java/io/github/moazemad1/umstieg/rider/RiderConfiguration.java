package io.github.moazemad1.umstieg.rider;

import java.net.http.HttpClient;
import java.time.Clock;
import java.time.Duration;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.boot.context.properties.EnableConfigurationProperties;
import org.springframework.boot.web.servlet.FilterRegistrationBean;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.jdbc.core.simple.JdbcClient;
import org.springframework.scheduling.annotation.EnableScheduling;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.transaction.support.TransactionTemplate;
import org.springframework.web.servlet.config.annotation.InterceptorRegistry;
import org.springframework.web.servlet.config.annotation.WebMvcConfigurer;

import jakarta.servlet.Filter;
import jakarta.servlet.http.HttpServletResponse;
import tools.jackson.databind.json.JsonMapper;

@Configuration(proxyBeanMethods = false)
@EnableScheduling
@EnableConfigurationProperties(RiderProperties.class)
class RiderConfiguration {

    @Bean
    Clock clock() {
        return Clock.systemUTC();
    }

    @Bean
    Devices devices(JdbcClient jdbc) {
        return new Devices(jdbc);
    }

    @Bean
    CodeCheck codeCheck(RiderProperties properties, Clock clock) {
        return new CodeCheck(properties.code(), clock);
    }

    @Bean
    CurrentTimetable currentTimetable(JdbcClient jdbc) {
        return new CurrentTimetable(jdbc);
    }

    @Bean
    LiveTimes liveTimes(JdbcClient jdbc) {
        return new LiveTimes(jdbc);
    }

    @Bean
    Connections connections(JdbcClient jdbc, TransactionTemplate transactions, CurrentTimetable timetable,
            LiveTimes live, Clock clock) {
        return new Connections(jdbc, transactions, timetable, live, clock);
    }

    @Bean
    PushSender pushSender(RiderProperties properties, Clock clock) {
        HttpClient client = HttpClient.newBuilder().connectTimeout(Duration.ofSeconds(5)).build();
        return new PushSender(client, properties.push(), JsonMapper.builder().build(), clock);
    }

    @Bean
    AlertSender alertSender(JdbcClient jdbc, Connections connections, Devices devices, PushSender push, Clock clock) {
        return new AlertSender(jdbc, connections, devices, push, clock);
    }

    @Bean
    OldDevices oldDevices(Devices devices, Clock clock) {
        return new OldDevices(devices, clock);
    }

    @Bean
    FilterRegistrationBean<Filter> securityHeaders() {
        return new FilterRegistrationBean<>((request, response, chain) -> {
            var headers = (HttpServletResponse) response;
            headers.setHeader("Content-Security-Policy",
                    "default-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'");
            headers.setHeader("X-Content-Type-Options", "nosniff");
            headers.setHeader("Referrer-Policy", "no-referrer");
            chain.doFilter(request, response);
        });
    }

    @Bean
    WebMvcConfigurer deviceCheck(Devices devices) {
        return new WebMvcConfigurer() {
            @Override
            public void addInterceptors(InterceptorRegistry registry) {
                registry.addInterceptor(new DeviceCheck(devices)).addPathPatterns("/api/**");
            }
        };
    }

    static class OldDevices {

        private static final Logger log = LoggerFactory.getLogger(OldDevices.class);

        private final Devices devices;
        private final Clock clock;

        OldDevices(Devices devices, Clock clock) {
            this.devices = devices;
            this.clock = clock;
        }

        @Scheduled(cron = "0 40 * * * *")
        void delete() {
            int deleted = devices.deleteOld(clock.instant().minus(Connections.KEPT));
            if (deleted > 0) {
                log.info("deleted {} old connections and devices", deleted);
            }
        }
    }
}
