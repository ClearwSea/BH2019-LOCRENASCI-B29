package local.bh3.server19probe;

import android.content.Context;
import android.content.SharedPreferences;
import android.util.JsonReader;
import android.util.Log;
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.util.regex.Pattern;

/** Synchronize only the two Unity display hints used by the offline client. */
final class OfflineDisplay {
    private static final Pattern PREVIOUS = Pattern.compile("(?i)%22_lastLoginUserId%22%3A[0-9]+");
    private static final Pattern UNUSED_DIALOG = Pattern.compile("(?i)%22_isShowedBirthdayDialog%22%3Afalse");
    private static final String SHOWN = "%22_isShowedBirthdayDialog%22%3Atrue";

    private static long currentUid(Context context) throws IOException {
        File account = new File(context.getFilesDir(), "save/account.json");
        try (JsonReader reader = new JsonReader(new InputStreamReader(
                new FileInputStream(account), StandardCharsets.UTF_8))) {
            reader.beginObject();
            while (reader.hasNext()) {
                if ("uid".equals(reader.nextName())) return reader.nextLong();
                reader.skipValue();
            }
        }
        return 0;
    }

    @SuppressWarnings("deprecation")
    static void prepare(Context context) {
        try {
            long uid = currentUid(context);
            if (uid <= 0) return;
            SharedPreferences prefs = context.getSharedPreferences(
                    context.getPackageName() + ".v2.playerprefs", Context.MODE_MULTI_PROCESS);
            String key = "USD_" + uid;
            String general = prefs.getString("GENERAL_DATA", "");
            String player = prefs.getString(key, "");
            String updated = PREVIOUS.matcher(general).replaceFirst("%22_lastLoginUserId%22%3A" + uid);
            // No JP store in the offline edition. Leave the user's other settings intact.
            String display = player.isEmpty() ? "%7B" + SHOWN + "%7D"
                    : UNUSED_DIALOG.matcher(player).replaceFirst(SHOWN);
            SharedPreferences.Editor edit = prefs.edit();
            if (!updated.equals(general)) edit.putString("GENERAL_DATA", updated);
            if (!display.equals(player)) edit.putString(key, display);
            if (!edit.commit()) Log.w("OfflineDisplay", "Display hints not saved");
        } catch (IOException | RuntimeException error) {
            Log.w("OfflineDisplay", "Cannot prepare offline display hints");
        }
    }
}
