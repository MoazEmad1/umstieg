package io.github.moazemad1.umstieg.rtsink;

import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.support.TransactionTemplate;

@Configuration(proxyBeanMethods = false)
class SinkConfiguration {

    @Bean
    ChangeRepository changeRepository(JdbcTemplate jdbc, TransactionTemplate transactions) {
        return new ChangeRepository(jdbc, transactions);
    }
}
