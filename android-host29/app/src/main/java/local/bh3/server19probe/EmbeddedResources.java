package local.bh3.server19probe;

import android.content.Context;
import android.system.Os;
import android.system.OsConstants;
import org.json.*;
import java.io.*;
import java.security.MessageDigest;
import java.util.*;
import java.util.zip.*;

/** Only application-owned directories; never writes account data. */
final class EmbeddedResources {
    static final class VideoRequired extends IOException {
        VideoRequired() { super("资源缺失或校验不符，请选择配套资源 ZIP"); }
    }
    interface Progress {
        void update(String text);
        /** Bytes actually read for the named phase. Completion is reported only after validation. */
        default void stage(String phase, long completed, long total) { }
        /** The phase required no work for this launch. */
        default void skipped(String phase) { }
    }
    private static long totalBytes(Map<String, JSONObject> entries) throws Exception {
        long total = 0;
        for (JSONObject item : entries.values()) total = Math.addExact(total, item.getLong("size"));
        return total;
    }
    private static final class BytesProgress {
        final Progress target; final String phase; final long total;
        long done; int lastPercent = -1;
        BytesProgress(Progress target, String phase, long total) {
            this.target = target; this.phase = phase; this.total = Math.max(1, total);
            report(false);
        }
        void add(int bytes) { done += bytes; report(false); }
        void report(boolean complete) {
            int percent = complete ? 100 : (int)Math.min(99, (done * 100L) / total);
            if (percent != lastPercent) {
                lastPercent = percent;
                target.stage(phase, complete ? total : Math.min(done, total - 1), total);
            }
        }
        void finish() { report(true); }
    }
    static String hash(byte[] data) throws Exception {
        byte[] digest = MessageDigest.getInstance("SHA-256").digest(data);
        return hex(digest);
    }
    static String hex(byte[] bytes) {
        StringBuilder result = new StringBuilder();
        for (byte b : bytes) result.append(String.format(java.util.Locale.ROOT, "%02x", b & 255));
        return result.toString();
    }
    static byte[] read(InputStream in) throws IOException {
        try (InputStream source = in; ByteArrayOutputStream out = new ByteArrayOutputStream()) {
            byte[] buffer = new byte[65536]; int count;
            while ((count = source.read(buffer)) != -1) out.write(buffer, 0, count);
            return out.toByteArray();
        }
    }
    private static final String OBB_ENTRY="obb/main.190.local.bh3.locrenasci.s29.obb";
    static File target(Context context, String name) throws Exception {
        File root;
        String relative;
        if (name.startsWith("external/assets/Video/")) {
            File external = context.getExternalFilesDir(null);
            if (external == null) throw new IOException("资源存储暂不可用");
            root = new File(external, "assets/Video"); relative = name.substring("external/assets/Video/".length());
        } else if (name.startsWith("external/assets/Audio/GeneratedSoundBanks/Android/")) {
            File external = context.getExternalFilesDir(null);
            if (external == null) throw new IOException("资源存储暂不可用");
            root = new File(external, "assets/Audio/GeneratedSoundBanks/Android");
            relative = name.substring("external/assets/Audio/GeneratedSoundBanks/Android/".length());
        } else if (name.startsWith("external/StreamingAsb/")) {
            File external = context.getExternalFilesDir(null);
            if (external == null) throw new IOException("资源存储暂不可用");
            root = new File(external, "StreamingAsb");
            relative = name.substring("external/StreamingAsb/".length());
        } else if (OBB_ENTRY.equals(name)) {
            root = context.getObbDir();
            if (root == null) throw new IOException("主资源存储（OBB）暂不可用");
            relative = "main.190." + context.getPackageName() + ".obb";
        } else throw new IOException("Unknown resource destination");
        if (relative.isEmpty() || relative.indexOf('\\') >= 0) throw new IOException("Invalid resource path");
        for (String component : relative.split("/", -1))
            if (component.isEmpty() || component.equals(".") || component.equals("..")) throw new IOException("Invalid resource path");
        File file = new File(root, relative).getCanonicalFile();
        if (!file.getPath().startsWith(root.getCanonicalPath() + File.separator)) throw new IOException("Invalid resource path");
        return file;
    }
    private static void extract(Context context, InputStream source, Map<String, JSONObject> expected, Progress progress, BytesProgress bytes) throws Exception {
        int done = 0, total = expected.size();
        byte[] pendingIndex = null;
        try (ZipInputStream zip = new ZipInputStream(source)) {
            ZipEntry entry; byte[] buffer = new byte[131072];
            while ((entry = zip.getNextEntry()) != null) {
                JSONObject item = expected.remove(entry.getName());
                if (item == null) throw new IOException("资源包不匹配");
                File file = target(context, entry.getName());
                File parent = file.getParentFile();
                if (!parent.mkdirs() && !parent.isDirectory()) throw new IOException("无法创建资源目录");
                if (file.exists()) {
                    if (VIDEO_INDEX.equals(entry.getName()) && previousVideoIndex(file)) {
                        // Keep the previous list usable until all of its new movies are installed.
                        int length = item.getInt("size");
                        pendingIndex = new byte[length];
                        new DataInputStream(zip).readFully(pendingIndex);
                        if (zip.read() != -1 || !hash(pendingIndex).equals(item.getString("sha256")))
                            throw new IOException("视频清单校验失败，现有清单保持不变");
                        bytes.add(length);
                        done++;
                        continue;
                    }
                    if (!verified(file, item)) throw new IOException("现有资源与资源包不一致，未覆盖：" + entry.getName());
                    MessageDigest existingDigest = MessageDigest.getInstance("SHA-256");
                    long existingSize = 0; int count;
                    while ((count = zip.read(buffer)) != -1) {
                        existingSize += count;
                        if (existingSize > item.getLong("size")) throw new IOException("资源文件大小不匹配");
                        existingDigest.update(buffer, 0, count); bytes.add(count);
                    }
                    if (existingSize != item.getLong("size") || !hex(existingDigest.digest()).equals(item.getString("sha256")))
                        throw new IOException("资源包校验失败");
                    done++;
                    continue;
                }
                boolean expansion = OBB_ENTRY.equals(entry.getName());
                File part = expansion ? new File(parent, ".b29-main-190.part")
                                      : File.createTempFile(".resource-", ".part", parent);
                if (expansion && part.exists() && !part.delete())
                    throw new IOException("无法清理中断的主资源导入");
                if (expansion && parent.getUsableSpace() < item.getLong("size"))
                    throw new IOException("剩余空间不足，主资源需要约 1.8 GiB");

                MessageDigest digest = MessageDigest.getInstance("SHA-256"); long size = 0;
                try {
                    try (FileOutputStream out = new FileOutputStream(part)) {
                        int count;
                        while ((count = zip.read(buffer)) != -1) {
                            size += count;
                            if (size > item.getLong("size")) throw new IOException("资源文件大小不匹配");
                            out.write(buffer, 0, count); digest.update(buffer, 0, count);
                            bytes.add(count);
                        }
                        out.getFD().sync();
                    }
                    if (size != item.getLong("size") || !hex(digest.digest()).equals(item.getString("sha256")))
                        throw new IOException("Resource verification failed");
                    if (expansion) {
                        // A verified same-directory rename needs no second 1.8 GiB copy.
                        if (file.exists() || !part.renameTo(file))
                            throw new IOException("主资源安装失败，请检查存储空间");
                        done++;
                        progress.update("主资源已校验并导入 " + done + "/" + total);
                        continue;
                    }
                    // External emulated storage need not support hard links. Exclusive
                    // creation prevents replacing files belonging to an existing install.
                    java.io.FileDescriptor fd = Os.open(file.getPath(), OsConstants.O_WRONLY | OsConstants.O_CREAT | OsConstants.O_EXCL, 0600);
                    boolean published = false;
                    try {
                        try (FileInputStream in = new FileInputStream(part); FileOutputStream out = new FileOutputStream(fd)) {
                            int count; while ((count = in.read(buffer)) != -1) out.write(buffer, 0, count);
                            out.getFD().sync();
                        }
                        published = true;
                    } finally {
                        if (!published) file.delete();
                    }
                } finally {
                    part.delete();
                }
                done++;
                if (done % 30 == 0 || done == total) progress.update("正在解压离线资源 " + done + "/" + total + "，请稍候……");
            }
        }
        if (!expected.isEmpty()) throw new IOException("Missing resources");
        if (pendingIndex != null) {
            File file = target(context, VIDEO_INDEX);
            if (!previousVideoIndex(file)) throw new IOException("导入期间视频清单发生变化，未覆盖");
            writeIndex(file, pendingIndex, null);
        }
    }
    static boolean verified(File file, JSONObject item) throws Exception { return verified(file, item, null); }
    private static boolean verified(File file, JSONObject item, BytesProgress bytes) throws Exception {
        boolean localized = StoryVoice29.NAME.equals(file.getName()) && file.length() == StoryVoice29.SIZE
                && StoryVoice29.BASE.equals(item.getString("sha256"));
        if (!file.isFile() || (!localized && file.length() != item.getLong("size"))) return false;
        MessageDigest digest = MessageDigest.getInstance("SHA-256");
        try (InputStream in = new FileInputStream(file)) {
            byte[] buffer = new byte[131072]; int count;
            while ((count = in.read(buffer)) != -1) { digest.update(buffer, 0, count); if (bytes != null) bytes.add(count); }
        }
        return hex(digest.digest()).equals(localized ? StoryVoice29.RESULT : item.getString("sha256"));
    }
    /** Validate the entire selected pack before replacing any installed video. */
    static void verifyPack(InputStream source, Map<String, JSONObject> manifest) throws Exception {
        verifyPack(source, manifest, text -> { });
    }
    static void verifyPack(InputStream source, Map<String, JSONObject> manifest, Progress progress) throws Exception {
        Map<String, JSONObject> remaining = new HashMap<>(manifest);
        BytesProgress bytes = new BytesProgress(progress, "verify", totalBytes(manifest));
        try (ZipInputStream zip = new ZipInputStream(source)) {
            ZipEntry entry; byte[] buffer = new byte[131072];
            while ((entry = zip.getNextEntry()) != null) {
                JSONObject item = remaining.remove(entry.getName());
                if (item == null) throw new IOException("所选资源包不匹配，请选择配套的完整资源 ZIP");
                MessageDigest digest = MessageDigest.getInstance("SHA-256"); long size = 0; int count;
                while ((count = zip.read(buffer)) != -1) {
                    size += count;
                    if (size > item.getLong("size")) throw new IOException("资源文件大小不匹配");
                    digest.update(buffer, 0, count);
                    bytes.add(count);
                }
                if (size != item.getLong("size") || !hex(digest.digest()).equals(item.getString("sha256")))
                    throw new IOException("资源包校验失败，现有资源保持不变");
            }
        }
        if (!remaining.isEmpty()) throw new IOException("资源包缺少文件");
        bytes.finish();
    }
    private static final String VIDEO_INDEX="external/assets/Video/Version.txt";
    private static final String VIDEO_LINE="Video/B29_ActiveGacha.mp4\t1\n";
    // V0.1.0 and V0.2.0 shipped the same list. A running client adds VIDEO_LINE.
    private static boolean previousVideoIndex(File file) throws Exception {
        if (!file.isFile() || (file.length() != 6041 && file.length() != 6069)) return false;
        String digest = hash(read(new FileInputStream(file)));
        return digest.equals("794fc216218e0c6d90f20102faadb9e5470bf2a61ea808c8f724efa641f288f6")
                || digest.equals("937486f899a89849b860876fd53df92461754efebda547167d1c685e7cc5ef28");
    }
    private static final Set<String> SUPPLY_MOVIES=new HashSet<>(Arrays.asList(
        "external/assets/Video/Kiana_Gacha.mp4", "external/assets/Video/Himeko_Gacha_Fix.mp4",
        "external/assets/Video/2.9_Gacha.mp4"));

    // Extend the installed index only for native startup. Recover interrupted sessions
    // before the normal pack verifier runs, retaining all original integrity checks.
    private static void supplyIndex(File file, JSONObject item, boolean enable) throws Exception {
        int size=item.getInt("size");
        byte[] line=VIDEO_LINE.getBytes("UTF-8");
        if(!file.isFile() || file.length()!=(enable?size:size+line.length)) return;
        byte[] current=read(new FileInputStream(file));
        if(!enable && !Arrays.equals(Arrays.copyOfRange(current,size,current.length),line)) return;
        byte[] original=Arrays.copyOf(current,size);
        if(!hash(original).equals(item.getString("sha256"))) return;
        writeIndex(file,original,enable ? line : null);
    }
    private static void writeIndex(File file, byte[] original, byte[] suffix) throws Exception {
        File part=File.createTempFile("b29-index-", ".part", file.getParentFile());
        try {
            try(FileOutputStream out=new FileOutputStream(part)) {
                out.write(original);
                if(suffix != null) out.write(suffix);
                out.getFD().sync();
            }
            Os.rename(part.getPath(),file.getPath());
        } finally { part.delete(); }
    }

    static synchronized void prepare(Context context, android.net.Uri videoSource, Progress progress) throws Exception {
        byte[] raw = read(context.getAssets().open("client-resources.json"));
        JSONArray entries = new JSONObject(new String(raw, "UTF-8")).getJSONArray("entries");
        Map<String, JSONObject> resources = new LinkedHashMap<>();
        for (int i = 0; i < entries.length(); i++) {
            JSONObject item = entries.getJSONObject(i);
            String path = item.getString("path");
            target(context, path);
            if (item.getLong("size") < 0 || !item.getString("sha256").matches("[0-9a-f]{64}")
                    || !item.optString("pack", "video").equals(OBB_ENTRY.equals(path) ? "obb" : "video") || resources.put(path, item) != null)
                throw new IOException("Invalid resource manifest");
        }
        if (!resources.containsKey(OBB_ENTRY)) throw new IOException("资源清单缺少日服 190 主资源");
        String audio = "external/assets/Audio/GeneratedSoundBanks/Android/";
        if (!resources.containsKey("external/assets/Video/Version.txt")
                || !resources.containsKey(audio + "Version.txt")
                || !resources.containsKey(audio + "AUDIO_DLC_1_CN_2_8.pck")
                || !resources.containsKey(audio + "AUDIO_DLC_TEMP_CN_2_9.pck"))
            throw new IOException("资源清单缺少版本文件或中文音频");
        File index=target(context,VIDEO_INDEX);
        supplyIndex(index,resources.get(VIDEO_INDEX),false);
        if (videoSource != null) {
            progress.update("正在校验所选资源包，请稍候……");
            InputStream verify = context.getContentResolver().openInputStream(videoSource);
            if (verify == null) throw new IOException("无法读取所选资源包");
            verifyPack(verify, resources, progress);
            File mainFile = target(context, OBB_ENTRY);
            File obbRoot = mainFile.getParentFile();
            if (!obbRoot.mkdirs() && !obbRoot.isDirectory()) throw new IOException("无法创建主资源目录");
            File interrupted = new File(obbRoot, ".b29-main-190.part");
            if (interrupted.exists() && !interrupted.delete()) throw new IOException("无法清理中断的主资源导入");
            long needed = 0;
            for (Map.Entry<String, JSONObject> e : resources.entrySet()) {
                File destination = target(context, e.getKey());
                if (!destination.exists()) needed += e.getValue().getLong("size");
                else if (OBB_ENTRY.equals(e.getKey()) && !verified(destination, e.getValue()))
                    throw new IOException("现有主资源与本版本不匹配，未覆盖");
            }
            if (needed > obbRoot.getUsableSpace()) throw new IOException("可用空间不足，需至少 " +
                ((needed + 1048575L) / 1048576L) + " MiB");
            InputStream selected = context.getContentResolver().openInputStream(videoSource);
            if (selected == null) throw new IOException("无法读取所选资源包");
            BytesProgress bytes = new BytesProgress(progress, "extract", totalBytes(resources));
            extract(context, selected, new HashMap<>(resources), progress, bytes);
            bytes.finish();
        } else {
            progress.update("正在核对离线资源……");
            BytesProgress bytes = new BytesProgress(progress, "verify", totalBytes(resources));
            for (Map.Entry<String, JSONObject> item : resources.entrySet())
                if (!verified(target(context, item.getKey()), item.getValue(), bytes)
                        && !SUPPLY_MOVIES.contains(item.getKey())) throw new VideoRequired();
            bytes.finish();
            progress.skipped("extract");
        }
        String voice = audio + StoryVoice29.NAME;
        if (resources.containsKey(voice) && StoryVoice29.BASE.equals(resources.get(voice).getString("sha256"))) {
            progress.update("正在准备剧情语音……");
            StoryVoice29.install(target(context, voice));
        }
        try { supplyIndex(index,resources.get(VIDEO_INDEX),true); }
        catch (Exception e) { android.util.Log.w("B29Supply","Using static banners",e); }
    }
}
