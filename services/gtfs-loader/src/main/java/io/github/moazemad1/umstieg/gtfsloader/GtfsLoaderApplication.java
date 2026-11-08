package io.github.moazemad1.umstieg.gtfsloader;

import org.springframework.boot.SpringApplication;
import org.springframework.boot.autoconfigure.SpringBootApplication;
import org.springframework.boot.context.properties.ConfigurationPropertiesScan;

@SpringBootApplication
@ConfigurationPropertiesScan
public class GtfsLoaderApplication {

    public static void main(String[] args) {
        SpringApplication.run(GtfsLoaderApplication.class, args);
    }
}
