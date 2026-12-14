package local.bh3.server19probe;

import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.content.ServiceConnection;
import android.os.Bundle;
import android.os.Handler;
import android.os.IBinder;
import android.os.Looper;
import android.os.Message;
import android.os.Messenger;
import android.os.RemoteException;
import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.util.UUID;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.ExecutionException;
import java.util.concurrent.TimeUnit;
import org.json.JSONArray;
import org.json.JSONObject;
import local.bh3.r15.ServerService;

/** Uses the service's Save instance. Only temporary request data crosses the cache. */
final class EditorClient29 implements SaveEditorScreen.Backend {
    private static final int LIMIT = 16 * 1024 * 1024;
    private final Context context;
    private final String session = UUID.randomUUID().toString();

    EditorClient29(Context context) { this.context = context.getApplicationContext(); }

    static String readText(InputStream source) throws IOException {
        if (source == null) throw new IOException("无法打开文件");
        try (InputStream input = source; ByteArrayOutputStream output = new ByteArrayOutputStream()) {
            byte[] buffer = new byte[65536];
            int count;
            while ((count = input.read(buffer)) != -1) {
                if (output.size() + count > LIMIT) throw new IOException("存档文件超过 16 MB");
                output.write(buffer, 0, count);
            }
            byte[] data = output.toByteArray();
            return StandardCharsets.UTF_8.newDecoder().decode(java.nio.ByteBuffer.wrap(data)).toString();
        }
    }

    private Object call(String action, JSONObject args) throws Exception {
        File exchange = new File(context.getCacheDir(), "editor-" + UUID.randomUUID() + ".json");
        if (!exchange.createNewFile()) throw new IOException("无法准备存档请求");
        try {
            JSONObject request = new JSONObject().put("action", action).put("session", session).put("payload", args);
            try (FileOutputStream output = new FileOutputStream(exchange)) {
                byte[] data = request.toString().getBytes(StandardCharsets.UTF_8);
                if (data.length > LIMIT) throw new IOException("请求超过 16 MB");
                output.write(data);
            }
            send(exchange.getName());
            JSONObject reply = new JSONObject(readText(new FileInputStream(exchange)));
            if (!reply.optBoolean("ok")) throw new IOException(reply.optString("error", "无法执行存档操作"));
            return reply.get("result");
        } finally {
            exchange.delete();
        }
    }

    private void send(String exchange) throws Exception {
        CompletableFuture<Void> complete = new CompletableFuture<>();
        Messenger reply = new Messenger(new Handler(Looper.getMainLooper(), response -> {
            if (response.what == ServerService.EDIT) complete.complete(null);
            else complete.completeExceptionally(new IOException(response.getData().getString("error", "存档服务连接失败")));
            return true;
        }));
        ServiceConnection connection = new ServiceConnection() {
            @Override public void onServiceConnected(ComponentName name, IBinder binder) {
                Message message = Message.obtain(null, ServerService.EDIT);
                Bundle data = new Bundle();
                data.putString("exchange", exchange);
                message.setData(data);
                message.replyTo = reply;
                try { new Messenger(binder).send(message); }
                catch (RemoteException error) { complete.completeExceptionally(error); }
            }
            @Override public void onServiceDisconnected(ComponentName name) {
                complete.completeExceptionally(new IOException("存档服务已断开"));
            }
        };
        if (!context.bindService(new Intent(context, ServerService.class), connection, Context.BIND_AUTO_CREATE)) {
            throw new IOException("无法连接存档服务");
        }
        try { complete.get(90, TimeUnit.SECONDS); }
        catch (ExecutionException error) { throw new IOException(error.getCause().getMessage(), error.getCause()); }
        finally { context.unbindService(connection); }
    }

    @Override public JSONArray sources() throws Exception {
        return (JSONArray) call("sources", new JSONObject());
    }
    @Override public JSONObject load(String sourceId) throws Exception {
        return (JSONObject) call("load", new JSONObject().put("id", sourceId));
    }
    @Override public JSONObject create(long uid, String kind) throws Exception {
        return (JSONObject) call("create", new JSONObject().put("uid", uid).put("kind", kind));
    }
    @Override public JSONObject apply(JSONObject account, JSONObject operation) throws Exception {
        return (JSONObject) call("apply", new JSONObject().put("account", account).put("operation", operation));
    }
    @Override public void save(JSONObject account) throws Exception {
        call("save", new JSONObject().put("account", account));
    }
    @Override public void close() throws Exception { call("close", new JSONObject()); }
    void importSave(String json) throws Exception { call("import", new JSONObject().put("content", json)); }
    String exportSave() throws Exception {
        return ((JSONObject) call("export", new JSONObject())).getJSONObject("account").toString(2) + "\n";
    }
}
