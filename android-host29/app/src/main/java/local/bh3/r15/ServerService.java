package local.bh3.r15;

import android.app.*;
import android.content.Intent;
import android.os.*;
import android.util.Log;
import com.chaquo.python.Python;
import com.chaquo.python.android.AndroidPlatform;
import java.util.ArrayList;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/** Serializes lifecycle requests and reports readiness only after real probes. */
public class ServerService extends Service {
    public static final int EDIT = 3;
    public static final int STOP = 8;
    private final ExecutorService worker = Executors.newSingleThreadExecutor();
    private final Handler main = new Handler(Looper.getMainLooper());
    private final ArrayList<Messenger> stopReplies = new ArrayList<>();
    private boolean running, stopping, stopped;
    private final Messenger endpoint = new Messenger(new Handler(Looper.getMainLooper(), message -> {
        if (message.replyTo == null || message.what < 1 || message.what > STOP) return true;
        if (message.what == STOP) { requestStop(message.replyTo); return true; }
        if (stopping) { respond(message.replyTo, 2, "游戏服务正在关闭"); return true; }
        int action = message.what;
        if (action != 1 && action != EDIT) {
            respond(message.replyTo, 2, "不支持该存档操作");
            return true;
        }
        Messenger reply = message.replyTo;
        String exchange = message.getData().getString("exchange");
        worker.execute(() -> {
            try {
                if (!running) {
                    if (!Python.isStarted()) Python.start(new AndroidPlatform(this));
                    Python.getInstance().getModule("process_guard").callAttr("acquire", this);
                    running = true;
                    try { Python.getInstance().getModule("r29_entry").callAttr("start", this); }
                    catch (Throwable error) { drain(); throw error; }
                }
                if (action == EDIT) {
                    Python.getInstance().getModule("r29_entry").callAttr("edit", this, exchange);
                }
                respond(reply, action, null);
            } catch (Throwable error) {
                Log.e("R29Server", action == EDIT ? "Save operation failed" : "Startup failed", error);
                respond(reply, 2, action == EDIT ? "无法执行存档操作" : error.toString());
            }
        });
        return true;
    }));

    private static void respond(Messenger client, int code, String error) {
        Message response = Message.obtain(null, code);
        if (error != null) { Bundle data = new Bundle(); data.putString("error", error); response.setData(data); }
        try { client.send(response); } catch (RemoteException e) { Log.d("R29Server", "Launcher disconnected", e); }
    }
    private void drain() {
        if (!running) return;
        Python.getInstance().getModule("r29_entry").callAttr("stop");
        Python.getInstance().getModule("process_guard").callAttr("release");
        running = false;
    }
    private void requestStop(Messenger client) {
        if (stopped) { if (client != null) respond(client, STOP, null); return; }
        if (client != null) stopReplies.add(client);
        if (stopping) return;
        stopping = true;
        worker.execute(() -> {
            String failure = null;
            try { drain(); } catch (Throwable error) { Log.e("R29Server", "Shutdown failed; retaining guard", error); failure = error.toString(); }
            final String result = failure;
            main.post(() -> {
                if (result == null) { stopped = true; stopForeground(true); stopSelf(); }
                for (Messenger reply : stopReplies) respond(reply, result == null ? STOP : 2, result);
                stopReplies.clear();
                if (result != null) stopping = false;
            });
        });
    }
    @Override public void onCreate() {
        super.onCreate();
        if (Build.VERSION.SDK_INT >= 26) ((NotificationManager)getSystemService(NOTIFICATION_SERVICE))
            .createNotificationChannel(new NotificationChannel("r15", "游戏服务", NotificationManager.IMPORTANCE_LOW));
        Notification.Builder notification = Build.VERSION.SDK_INT >= 26 ? new Notification.Builder(this, "r15") : new Notification.Builder(this);
        startForeground(15, notification.setContentTitle("游戏服务").setContentText("离线单机模式").setSmallIcon(android.R.drawable.ic_dialog_info).build());
    }
    @Override public int onStartCommand(Intent intent, int flags, int id) { return START_NOT_STICKY; }
    @Override public IBinder onBind(Intent intent) { return endpoint.getBinder(); }
    @Override public void onTaskRemoved(Intent intent) { requestStop(null); super.onTaskRemoved(intent); }
    @Override public void onDestroy() {
        stopping = true;
        worker.execute(() -> { try { drain(); } catch (Throwable error) { Log.e("R29Server", "Shutdown failed; retaining guard", error); } });
        worker.shutdown();
        super.onDestroy();
    }
}
