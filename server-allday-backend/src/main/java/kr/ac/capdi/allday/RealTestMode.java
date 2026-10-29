package kr.ac.capdi.allday;

import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Service;

/** Retained login accounts can exercise physical equipment without presentation fixtures. */
@Service
public class RealTestMode {
    public final boolean enabled;
    public RealTestMode(@Value("${allday.real-test-enabled:false}") boolean enabled,
            @Value("${allday.demo-seed-enabled:false}") boolean seed,
            @Value("${allday.demo-worker-enabled:false}") boolean worker,
            @Value("${allday.dev-seed-enabled:false}") boolean devSeed) {
        if(enabled&&(seed||worker||devSeed))throw new IllegalStateException("실장비 시험에서는 데모/개발 seed와 모의 worker를 끄세요.");
        this.enabled=enabled;
    }
    public String name(){return enabled?"REAL_TEST":"DEMO";}
}
