package io.github.moazemad1.umstieg.rider;

import java.util.List;

import org.springframework.boot.SpringApplication;
import org.springframework.boot.autoconfigure.SpringBootApplication;

@SpringBootApplication
public class RiderApplication {

    public static void main(String[] args) {
        if (List.of(args).contains("keys")) {
            PushKeys keys = PushKeys.generate();
            System.out.println("RIDER_PUSH_PUBLIC_KEY=" + keys.publicText());
            System.out.println("RIDER_PUSH_PRIVATE_KEY=" + keys.privateText());
            return;
        }
        SpringApplication.run(RiderApplication.class, args);
    }
}
