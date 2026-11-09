package io.github.moazemad1.umstieg.rtpublisher;

import org.springframework.boot.SpringApplication;
import org.springframework.boot.autoconfigure.SpringBootApplication;
import org.springframework.boot.context.properties.ConfigurationPropertiesScan;

@SpringBootApplication
@ConfigurationPropertiesScan
public class RtPublisherApplication {

    public static void main(String[] args) {
        SpringApplication.run(RtPublisherApplication.class, args);
    }
}
