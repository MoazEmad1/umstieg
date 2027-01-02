package io.github.moazemad1.umstieg.rider;

import static java.nio.charset.StandardCharsets.UTF_8;
import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import java.security.GeneralSecurityException;

import org.junit.jupiter.api.Test;

class PushMessageTest {

    private static final String PHONE_KEY =
            "BCVxsr7N_eNgVRqvHtD0zTZsEc6-VV-JvLexhqUzORcxaOzi6-AYWXvTBHm4bjyPjs7Vd8pZGH6SRpkNtoIAiw4";
    private static final String PHONE_SECRET = "BTBZMqHH6r4Tts7J_aSIgg";

    @Test
    void encryptsTheExampleFromRfc8291() throws GeneralSecurityException {
        var once = PushKeys.of(
                "BP4z9KsN6nGRTbVYI_c7VJSPQTBtkgcy27mlmlMoZIIgDll6e3vCYLocInmYWAmS6TlzAC8wEqKK6PBru3jl7A8",
                "yfWPiYE-n46HLnH0KqZOF1fJJU3MYrct3AELtAQ-oRw");

        byte[] body = PushMessage.encrypt("When I grow up, I want to be a watermelon".getBytes(UTF_8),
                PushKeys.decode(PHONE_KEY), PushKeys.decode(PHONE_SECRET), once, PushKeys.decode("DGv6ra1nlYgDCS1FRnbzlw"));

        assertThat(PushKeys.encode(body)).isEqualTo(
                "DGv6ra1nlYgDCS1FRnbzlwAAEABBBP4z9KsN6nGRTbVYI_c7VJSPQTBtkgcy27mlmlMoZIIgDll6e3vCYLocInmYWA"
                        + "mS6TlzAC8wEqKK6PBru3jl7A_yl95bQpu6cVPTpK4Mqgkf1CXztLVBSt2Ks3oZwbuwXPXLWyouBWLVWGNWQexSgSxs"
                        + "j_Qulcy4a-fN");
    }

    @Test
    void refusesAKeyThatIsNotOnTheCurve() {
        byte[] key = PushKeys.decode(PHONE_KEY);
        key[64] ^= 1;

        assertThatThrownBy(() -> PushMessage.encrypt(new byte[1], key, PushKeys.decode(PHONE_SECRET)))
                .isInstanceOf(GeneralSecurityException.class).hasMessage("point is not on the curve");
    }

    @Test
    void refusesATextThatDoesNotFit() {
        assertThatThrownBy(() -> PushMessage.encrypt(new byte[3994], PushKeys.decode(PHONE_KEY), PushKeys.decode(PHONE_SECRET)))
                .isInstanceOf(IllegalArgumentException.class);
    }

    @Test
    void writesKeysAsText() {
        for (int i = 0; i < 300; i++) {
            PushKeys keys = PushKeys.generate();
            PushKeys read = PushKeys.of(keys.publicText(), keys.privateText());

            assertThat(read.privateKey().getS()).isEqualTo(keys.privateKey().getS());
            assertThat(read.publicKey().getW()).isEqualTo(keys.publicKey().getW());
            assertThat(keys.publicText()).hasSize(87);
            assertThat(keys.privateText()).hasSize(43);
        }
    }
}
