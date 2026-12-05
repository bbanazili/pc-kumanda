package com.tc15.kumanda;
import android.content.*;
/** adb'den gelen yayın: com.tc15.kumanda.CAL (son-okuma.wav'ı çal) / com.tc15.kumanda.DUR.
 *  Alıcı DUMP izniyle korunur: yalnız adb shell (ve sistem) gönderebilir; yol alınmaz, dosya sabittir. */
public class Cal extends BroadcastReceiver {
    @Override public void onReceive(Context c, Intent i) {
        if ("com.tc15.kumanda.DUR".equals(i.getAction())) Oynatici.dur(); else Oynatici.cal(c);
    }
}
