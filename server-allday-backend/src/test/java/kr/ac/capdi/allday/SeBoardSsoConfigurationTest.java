package kr.ac.capdi.allday;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.github.benmanes.caffeine.cache.Ticker;
import java.net.URI;
import java.time.Clock;
import java.util.List;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.support.StaticListableBeanFactory;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

class SeBoardSsoConfigurationTest {
    private static final String SECRET = "unit-test-sso-secret-not-for-deployment";
    private static final String BACKEND = "http://seboard-backend.seboard.svc.cluster.local:8080";
    private static final String PORTAL = "https://seboard.site/allday/sso";
    private static final String PUBLIC = "https://seboard.site";

    @Test
    void backendMayUseClusterServiceOverHttp() {
        assertThat(sso(BACKEND, PORTAL, PUBLIC).enabled()).isTrue();
        assertThat(SeBoardAuthentication.configuredUri("http://SEBOARD-Backend.seboard.svc.cluster.local:80/", "", true))
            .isEqualTo(URI.create("http://seboard-backend.seboard.svc.cluster.local"));
    }

    @Test
    void portalAndPublicOriginStayHttpsOnly() {
        assertThatThrownBy(() -> sso(BACKEND, "http://seboard-frontend.seboard.svc.cluster.local/allday/sso", PUBLIC))
            .isInstanceOf(IllegalArgumentException.class);
        assertThatThrownBy(() -> sso(BACKEND, PORTAL, "http://seboard-frontend.seboard.svc.cluster.local"))
            .isInstanceOf(IllegalArgumentException.class);
    }

    @Test
    void backendRejectsOtherHttpAddresses() {
        for (String url : List.of("http://seboard.site", "http://svc.cluster.local",
                "http://seboard-backend.seboard.svc.cluster.local.evil.example",
                "http://user@seboard-backend.seboard.svc.cluster.local",
                "http://seboard-backend.seboard.svc.cluster.local/v1",
                "http://seboard-backend.seboard.svc.cluster.local?x=1")) {
            assertThatThrownBy(() -> sso(url, PORTAL, PUBLIC)).as(url).isInstanceOf(IllegalArgumentException.class);
        }
    }

    @Test
    void callbackReturnsToRentalWeb() {
        var sso = sso(BACKEND, PORTAL, PUBLIC);
        assertThat(sso.publicLocation(null)).isEqualTo(URI.create("https://seboard.site/allday/"));
        assertThat(sso.publicLocation("expired")).isEqualTo(URI.create("https://seboard.site/allday/?sso=expired"));
    }

    private static SeBoardAuthentication sso(String backend, String portal, String publicOrigin) {
        return new SeBoardAuthentication(backend, portal, publicOrigin, SECRET, "ROLE_KUMOH", new ObjectMapper(), null,
            Clock.systemUTC(), new StaticListableBeanFactory().getBeanProvider(Ticker.class));
    }
}
