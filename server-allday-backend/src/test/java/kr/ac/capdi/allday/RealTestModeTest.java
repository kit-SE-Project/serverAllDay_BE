package kr.ac.capdi.allday;

import org.junit.jupiter.api.Test;
import static org.assertj.core.api.Assertions.*;

class RealTestModeTest {
    @Test void realEquipmentModeCannotStartPresentationWorkersOrSeeds() {
        assertThatThrownBy(()->new RealTestMode(true,true,false,false)).isInstanceOf(IllegalStateException.class);
        assertThatThrownBy(()->new RealTestMode(true,false,true,false)).isInstanceOf(IllegalStateException.class);
        assertThatThrownBy(()->new RealTestMode(true,false,false,true)).isInstanceOf(IllegalStateException.class);
        assertThat(new RealTestMode(true,false,false,false).name()).isEqualTo("REAL_TEST");
    }
}
