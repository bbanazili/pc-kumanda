package com.tc15.kumanda;
import android.content.*;
/** ADB bağlantısı kalıcı olsun: Açılışta kablosuz hata ayıklamayı açar
 *  (pm grant ile WRITE_SECURE_SETTINGS verildi); PC bu bilgisayarla eşleşmiş olduğundan kodsuz bağlanır. */
public class Acilis extends BroadcastReceiver {
    public static void adbAc(Context c) {
        try { android.provider.Settings.Global.putInt(c.getContentResolver(), "adb_enabled", 1);
              android.provider.Settings.Global.putInt(c.getContentResolver(), "adb_wifi_enabled", 1); } catch (Exception e) { }
    }
    @Override public void onReceive(Context c, Intent i) {
        adbAc(c);
        try { if (android.os.Build.VERSION.SDK_INT >= 26) c.startForegroundService(new Intent(c, Servis.class)); else c.startService(new Intent(c, Servis.class)); } catch (Exception e) { }
    }
}
