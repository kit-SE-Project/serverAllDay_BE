package kr.ac.capdi.allday;

import org.springframework.boot.*;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.core.annotation.Order;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Component;

@Component @Order(0) @ConditionalOnProperty(name="allday.demo-auth-enabled",havingValue="true")
public class DemoEnvironment implements ApplicationRunner {
    private final JdbcTemplate db;
    public DemoEnvironment(JdbcTemplate db){this.db=db;}
    @Override public void run(ApplicationArguments args){DemoSeed.guard(db);}
}
