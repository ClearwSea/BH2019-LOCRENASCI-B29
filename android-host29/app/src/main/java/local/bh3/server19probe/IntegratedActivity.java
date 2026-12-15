package local.bh3.server19probe;

import android.app.Activity;
import android.content.*;
import android.net.Uri;
import android.os.*;
import java.io.*;
import java.nio.charset.StandardCharsets;

/** Standalone service harness using the original launcher presentation. */
public class IntegratedActivity extends Activity {
    private static final int SELECT_RESOURCE = 20, IMPORT_SAVE = 21, EXPORT_SAVE = 22;
    private static final String PREF_NOTICE_ACK_VERSION = "notice_ack_version";
    private static final String PREF_DAMAGE_BOOST = "damage_boost";
    private CountDownTimer noticeTimer;
    private LauncherScreen screen;
    private SaveEditorScreen editor;
    private Uri resource;
    private boolean saveImported;
    private boolean badPackage, ready, busy, bound, running;
    private final Handler main = new Handler(Looper.getMainLooper());
    private final Messenger replies = new Messenger(new Handler(Looper.getMainLooper(), msg -> {
        if (msg.what == 1) {
            busy = false; running = true; controls();
            screen.stage(5, "本地服务端已就绪。");
            launchGame();
        } else if (msg.what == 2) {
            busy = false; running = false; if (bound) { unbindService(this.connection); bound = false; } controls();
            screen.failure("服务端启动失败：" + msg.getData().getString("error", "未知错误"));
        }
        return true;
    }));
    private final ServiceConnection connection = new ServiceConnection() {
        @Override public void onServiceConnected(ComponentName name, IBinder binder) {
            Message request = Message.obtain(null, 1); request.replyTo = replies;
            try { new Messenger(binder).send(request); }
            catch (RemoteException e) { busy = false; controls(); screen.failure("服务端连接失败：" + e); }
        }
        @Override public void onServiceDisconnected(ComponentName name) {
            bound = false; running = false; busy = false; controls(); screen.failure("服务端连接已断开。");
        }
    };
    private void controls() { screen.controls(ready && !busy, busy, ready || (badPackage && accountFile().isFile())); }
    void unavailable() { screen.status("此功能尚未迁移到 2019 独立宿主。"); }
    @Override public void onCreate(Bundle state) {
        setTheme(android.R.style.Theme_Material_NoActionBar); super.onCreate(state);
        screen = new LauncherScreen(this, new LauncherScreen.Actions() {
            public void selectResource() {
                Intent picker = new Intent(Intent.ACTION_OPEN_DOCUMENT).addCategory(Intent.CATEGORY_OPENABLE).setType("*/*");
                picker.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION | Intent.FLAG_GRANT_PERSISTABLE_URI_PERMISSION);
                startActivityForResult(picker, SELECT_RESOURCE);
            }
            public void selectSave() { selectSaveFile(false); }
            public void exportSave() { selectSaveFile(true); }
            public void editSave() { openEditor(); }
            public void adjustServer() { unavailable(); }
            public void changeDamage(boolean enabled) {
                getPreferences(Activity.MODE_PRIVATE).edit().putBoolean(PREF_DAMAGE_BOOST, enabled).apply();
                try {
                    DamageMode.apply(IntegratedActivity.this, enabled ? 20 : 1);
                    screen.status(enabled ? "辅助伤害 20× 已开启，下次进战生效。" : "已切回原版 1× 伤害。");
                } catch (Exception e) {
                    screen.status(e.getMessage() == null ? "伤害倍率已保存，请完全重启游戏生效。" : e.getMessage());
                }
            }
            public void start() { prepare(); }
        }, "禁止非法倒卖\n" +
            "该项目完全免费，仅供技术交流学习，如果你是从拼多多/淘宝/闲鱼等电商平台获取，说明你被骗了，请立即退款并举报。\n\n" +
            "遇到问题之前请确保当前是最新构建版！\n" +
            "遇到问题之前请确保当前是最新构建版！\n" +
            "遇到问题之前请确保当前是最新构建版！\n\n" +
            "仅在特定开发平台验证，不做可玩性技术承诺。\n" +
            "以下情况出现问题（例如卡死，崩溃）是可预见的：\n" +
            "1.过高的Android版本\n" +
            "2.纯64位处理器，且系统内无可靠转译层\n" +
            "3.部分联发科天玑，新款海思麒麟处理器机型，如\n" +
            "　　部分采用Mali GPU的新款机型\n" +
            "　　采用Maleoon GPU的机型");
        AbiCheck.Result result = StartupArchitecture.check(this);
        badPackage = result == AbiCheck.Result.BAD_PACKAGE;
        screen.render();
        updateChoices();
        controls();
        if (result != AbiCheck.Result.OK) {
            if (badPackage) screen.failure("架构检查未通过，请备份存档并核对安装包。");
            StartupArchitecture.explain(this, result, this::beginNotice,
                    accountFile().isFile() ? () -> selectSaveFile(true) : null);
            return;
        }
        beginNotice();
    }
    private File accountFile() { return new File(getFilesDir(), "save/account.json"); }

    private void beginNotice() {
        if (badPackage || isFinishing() || isDestroyed()) return;
        String acknowledged = getPreferences(Activity.MODE_PRIVATE).getString(PREF_NOTICE_ACK_VERSION, "");
        if (!LauncherScreen.VERSION.equals(acknowledged)) {
            screen.showMandatoryNotice(() -> {
                getPreferences(Activity.MODE_PRIVATE).edit().putString(PREF_NOTICE_ACK_VERSION, LauncherScreen.VERSION).apply();
                ready = true; controls(); screen.status("请选择资源包后启动本地服务端。");
            });
        } else {
            screen.status("请阅读公告，3 秒后可开始游戏……");
            noticeTimer = new CountDownTimer(3000, 250) {
                @Override public void onTick(long remaining) {
                    screen.status("请阅读公告，" + Math.max(1, (remaining + 999) / 1000) + " 秒后可开始游戏……");
                }
                @Override public void onFinish() {
                    noticeTimer = null;
                    if (isFinishing() || isDestroyed()) return;
                    ready = true; controls(); screen.status("请选择资源包后启动本地服务端。");
                }
            }.start();
        }
    }
    @Override protected void onActivityResult(int request, int result, Intent data) {
        super.onActivityResult(request, result, data);
        if (result != RESULT_OK || data == null || data.getData() == null) return;
        Uri selected = data.getData();
        if (request == SELECT_RESOURCE) {
            resource = selected;
            try { getContentResolver().takePersistableUriPermission(resource, Intent.FLAG_GRANT_READ_URI_PERMISSION); }
            catch (SecurityException ignored) { }
            updateChoices();
            screen.status("资源包已选择，启动时将校验并导入。");
        } else if (request == IMPORT_SAVE || request == EXPORT_SAVE) transferSave(selected, request == EXPORT_SAVE);
    }
    private boolean damageBoostEnabled() {
        return getPreferences(Activity.MODE_PRIVATE).getBoolean(PREF_DAMAGE_BOOST, true);
    }
    private void updateChoices() {
        screen.choices(damageBoostEnabled(), resource == null ? "尚未选择" : "已选择资源包",
            resource == null ? "未选择" : "待校验", resource == null ? "请选择配套资源 ZIP。" : resource.toString(),
            saveImported ? "已导入存档" : "当前存档", saveImported ? "已导入" : "本地",
            saveImported ? "原存档已备份。" : "可导入或导出 2.9 存档（JSON）。");
    }
    private void selectSaveFile(boolean export) {
        if (busy || (!ready && !(badPackage && export && accountFile().isFile()))) return;
        Intent picker = new Intent(export ? Intent.ACTION_CREATE_DOCUMENT : Intent.ACTION_OPEN_DOCUMENT)
            .addCategory(Intent.CATEGORY_OPENABLE).setType(export ? "application/json" : "*/*");
        if (export) picker.putExtra(Intent.EXTRA_TITLE, "bh3-2019-save.json");
        startActivityForResult(picker, export ? EXPORT_SAVE : IMPORT_SAVE);
    }
    private void transferSave(Uri uri, boolean export) {
        if (busy) return;
        String action = export ? "导出" : "导入";
        busy = true;
        controls();
        screen.status("正在" + action + "存档…");
        new Thread(() -> {
            try {
                if (badPackage && export) {
                    // Export must still work if the Python host cannot load.
                    try (InputStream in = new FileInputStream(accountFile());
                         OutputStream out = getContentResolver().openOutputStream(uri, "wt")) {
                        if (out == null) throw new IOException("无法打开导出文件");
                        byte[] buf = new byte[8192];
                        for (int n; (n = in.read(buf)) != -1;) out.write(buf, 0, n);
                    }
                } else if (export) {
                    EditorClient29 client = new EditorClient29(this);
                    byte[] content = client.exportSave().getBytes(StandardCharsets.UTF_8);
                    try (OutputStream stream = getContentResolver().openOutputStream(uri, "wt")) {
                        if (stream == null) throw new IOException("无法打开导出文件");
                        stream.write(content);
                    }
                } else {
                    new EditorClient29(this).importSave(EditorClient29.readText(getContentResolver().openInputStream(uri)));
                }
                main.post(() -> {
                    if (isDestroyed()) return;
                    busy = false;
                    if (!export) saveImported = true;
                    updateChoices();
                    controls();
                    screen.status("存档已" + action);
                });
            } catch (Exception error) {
                main.post(() -> {
                    if (isDestroyed()) return;
                    busy = false;
                    controls();
                    screen.failure(action + "存档失败：" + error.getMessage());
                });
            }
        }, "host29-save-transfer").start();
    }
    private void prepare() {
        if (!ready || busy) return;
        int mode = damageBoostEnabled() ? 20 : 1;
        try { DamageMode.requireCanApply(this, mode); }
        catch (Exception e) { screen.failure(e.getMessage()); return; }
        if (running) {
            try { DamageMode.apply(this, mode); } catch (Exception ignored) { }
            launchGame();
            return;
        }
        busy = true; screen.begin(); controls();
        final Uri selected = resource;
        new Thread(() -> {
            try {
                DamageMode.apply(this, mode);
                EmbeddedResources.prepare(this, selected, new EmbeddedResources.Progress() {
                    public void update(String text) { main.post(() -> screen.status(text)); }
                    public void stage(String phase, long done, long total) {
                        main.post(() -> screen.progress(phase.equals("verify") ? 1 : 2, "正在准备资源", done, total));
                    }
                    public void skipped(String phase) { }
                });
                main.post(() -> { screen.stage(3, "离线资源已准备。"); startServer(); });
            } catch (Exception e) {
                main.post(() -> { busy = false; controls(); screen.failure("资源准备失败：" + e.getMessage()); });
            }
        }, "host29-prepare").start();
    }
    private void launchGame() {
        OfflineDisplay.prepare(this);
        Intent game = new Intent();
        game.setClassName(getPackageName(), "com.miHoYo.overridenativeactivity.OverrideNativeActivity");
        try { StartupArchitecture.launch(this); startActivity(game); finish(); }
        catch (ActivityNotFoundException error) { screen.failure("无法打开游戏：游戏组件未合并。"); }
    }
    private void startServer() {
        Intent service = new Intent(this, local.bh3.r15.ServerService.class);
        if (Build.VERSION.SDK_INT >= 26) startForegroundService(service); else startService(service);
        bound = bindService(service, connection, BIND_AUTO_CREATE);
        if (!bound) { busy = false; controls(); screen.failure("无法连接服务端。"); }
    }
    private void openEditor() {
        if (!ready || busy || editor != null) return;
        Intent service = new Intent(this, local.bh3.r15.ServerService.class);
        if (Build.VERSION.SDK_INT >= 26) startForegroundService(service); else startService(service);
        editor = new SaveEditorScreen(this, new EditorClient29(this), () -> { editor = null; screen.render(); controls(); });
        editor.show();
    }
    @Override public void onBackPressed() { if (editor != null) editor.close(); else super.onBackPressed(); }
    @Override protected void onDestroy() {
        if (noticeTimer != null) { noticeTimer.cancel(); noticeTimer = null; }
        if (screen != null) screen.destroy();
        main.removeCallbacksAndMessages(null);
        if (editor != null) editor.destroy(); if (bound) unbindService(connection); super.onDestroy();
    }
    @Override public void onConfigurationChanged(android.content.res.Configuration config) {
        super.onConfigurationChanged(config);
        if (editor != null) editor.render();
        else { screen.render(); controls(); }
    }
}
