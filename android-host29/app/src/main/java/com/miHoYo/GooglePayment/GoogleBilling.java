package com.miHoYo.GooglePayment;

import android.app.Activity;
import android.util.Log;
import java.lang.reflect.Method;
import java.net.URLEncoder;
import java.util.HashMap;
import java.util.Map;
import org.json.JSONArray;
import org.json.JSONObject;

/**
 * Offline replacement for JP 2.9 Google Play Billing bridge.
 * Returns local product metadata immediately so Recharge UI never hangs on
 * Google Play IabHelper setup, and completes offline purchase callbacks cleanly.
 */
public class GoogleBilling {
    private static final String TAG = "MiHoYoGoogleBilling";
    public static GoogleBilling mInstance = new GoogleBilling();

    private Activity _activity;
    private boolean _isDebug;

    private static final Map<String, PackInfo> PACKS = new HashMap<>();

    static {
        PACKS.put("local_hcoin_60_tier1", new PackInfo("60水晶", "¥6", 6_000_000L));
        PACKS.put("local_hcoin_300_tier5", new PackInfo("300水晶", "¥30", 30_000_000L));
        PACKS.put("local_hcoin_980_tier10", new PackInfo("980水晶", "¥98", 98_000_000L));
        PACKS.put("local_hcoin_1980_tier20", new PackInfo("1980水晶", "¥198", 198_000_000L));
        PACKS.put("local_hcoin_3280_tier50", new PackInfo("3280水晶", "¥328", 328_000_000L));
        PACKS.put("local_hcoin_6480_tier60", new PackInfo("6480水晶", "¥648", 648_000_000L));
        PACKS.put("local_hcoin_60", new PackInfo("60水晶", "¥6", 6_000_000L));
        PACKS.put("local_hcoin_300", new PackInfo("300水晶", "¥30", 30_000_000L));
        PACKS.put("local_hcoin_980", new PackInfo("980水晶", "¥98", 98_000_000L));
        PACKS.put("local_hcoin_1980", new PackInfo("1980水晶", "¥198", 198_000_000L));
        PACKS.put("local_hcoin_3280", new PackInfo("3280水晶", "¥328", 328_000_000L));
        PACKS.put("local_hcoin_6480", new PackInfo("6480水晶", "¥648", 648_000_000L));
    }

    private static final class PackInfo {
        final String title;
        final String price;
        final long micros;

        PackInfo(String title, String price, long micros) {
            this.title = title;
            this.price = price;
            this.micros = micros;
        }
    }

    private static void sendToUnity(String gameObject, String method, String arg) {
        if (gameObject == null || gameObject.isEmpty() || method == null || method.isEmpty()) {
            return;
        }
        try {
            Class<?> unityPlayer = Class.forName("com.unity3d.player.UnityPlayer");
            Method send = unityPlayer.getMethod(
                    "UnitySendMessage", String.class, String.class, String.class);
            send.invoke(null, gameObject, method, arg == null ? "" : arg);
        } catch (Throwable t) {
            Log.e(TAG, "UnitySendMessage failed: " + gameObject + "." + method, t);
        }
    }

    public void UnityInitial(Activity activity, boolean isDebug) {
        this._activity = activity;
        this._isDebug = isDebug;
        Log.i(TAG, "Offline GoogleBilling initialized");
    }

    public void UnityRequestProductData(
            String[] productIds, String callbackClass, String callbackMethod) {
        try {
            JSONArray arr = new JSONArray();
            if (productIds != null) {
                for (String pid : productIds) {
                    if (pid == null || pid.isEmpty()) {
                        continue;
                    }
                    PackInfo info = PACKS.get(pid);
                    if (info == null) {
                        info = new PackInfo(pid, "¥6", 6_000_000L);
                    }
                    JSONObject sku = new JSONObject();
                    sku.put("productId", pid);
                    sku.put("type", "inapp");
                    sku.put("price", info.price);
                    sku.put("price_amount_micros", info.micros);
                    sku.put("price_currency_code", "CNY");
                    sku.put("title", info.title);
                    sku.put("description", info.title);
                    arr.put(sku);
                }
            }
            final String payload = arr.toString();
            Log.i(TAG, "Offline RequestProductData -> " + callbackClass + "." + callbackMethod
                    + " count=" + arr.length());
            sendToUnity(callbackClass, callbackMethod, payload);
        } catch (Throwable t) {
            Log.e(TAG, "UnityRequestProductData failed", t);
        }
    }

    public void UnityPay(
            String productId, String userId, String callbackClass, String callbackMethod) {
        try {
            Log.i(TAG, "Offline UnityPay product=" + productId + " user=" + userId);
            if (callbackClass != null && !callbackClass.isEmpty()
                    && callbackMethod != null && !callbackMethod.isEmpty()) {
                JSONObject receipt = new JSONObject();
                receipt.put("orderId", "local_" + System.currentTimeMillis());
                receipt.put("packageName", "local.bh3.locrenasci.s29");
                receipt.put("productId", productId == null ? "" : productId);
                receipt.put("purchaseTime", System.currentTimeMillis());
                receipt.put("purchaseState", 0);
                receipt.put("purchaseToken", "local_offline_token");
                String encoded = URLEncoder.encode(receipt.toString(), "UTF-8");
                sendToUnity(callbackClass, callbackMethod, "data=" + encoded + "&sign=local_offline");
            }
        } catch (Throwable t) {
            Log.e(TAG, "UnityPay failed", t);
        }
    }

    public void UnityCheckRemedyRecharge(String callbackClass, String callbackMethod) {
        Log.i(TAG, "Offline UnityCheckRemedyRecharge ignored");
    }
}
