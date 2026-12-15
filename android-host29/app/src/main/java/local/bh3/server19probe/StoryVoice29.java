package local.bh3.server19probe;

import java.io.*;
import java.nio.ByteBuffer;
import java.nio.ByteOrder;
import java.security.MessageDigest;
import java.util.HashMap;
import java.util.Map;

/** B29 only. Resolve missing voiced lines from the installed bilingual PCK. */
final class StoryVoice29 {
    static final String NAME = "AUDIO_Default.pck";
    static final String BASE = "ecbd081bd5eef0c18a181e97326f6d00ec4575fd82d7f077ad925cab565e701a";
    static final String RESULT = "6a24d60f2209ff25391f7b7a50366a84c0427426033aac42822b466501a02348";
    static final long SIZE = 287910285L;
    // Only the 45 matched bilingual banks used by chapters 1 and 2.
    private static final long[] BANKS = {
        562060317L,562060318L,629170761L,629170762L,645948473L,645948474L,646095507L,
        662726060L,662726063L,662873092L,679503616L,679503619L,679650809L,679650810L,
        696281333L,696428393L,696428394L,713058918L,713205980L,713205983L,729836504L,
        729836505L,729836507L,729836510L,729983664L,746614092L,746614095L,746761253L,
        763538838L,780316424L,780316427L,1322147441L,1338925026L,1355702612L,1355702615L,
        1372480200L,1523478805L,1523478806L,3553717767L,3570495480L,3587273069L,
        3587273070L,3604050654L,3620828339L,3637605924L
    };
    private static ByteBuffer buffer(byte[] data) {
        return ByteBuffer.wrap(data).order(ByteOrder.LITTLE_ENDIAN);
    }
    private static ByteBuffer read(RandomAccessFile file, ByteBuffer index, int pos) throws IOException {
        byte[] data = new byte[index.getInt(pos + 8)];
        file.seek(index.getInt(pos + 12));
        file.readFully(data);
        return buffer(data);
    }
    private static int hierarchy(ByteBuffer bank) throws IOException {
        for (int i = 0; i + 8 <= bank.capacity(); i += 8 + bank.getInt(i + 4)) {
            if (bank.getInt(i) == 0x43524948) return i; // HIRC
        }
        throw new IOException("Missing HIRC");
    }
    private static int append(RandomAccessFile file, ByteBuffer idx, int pos) throws IOException {
        ByteBuffer cn = read(file, idx, pos - 20), jp = read(file, idx, pos);
        int ch = hierarchy(cn), jh = hierarchy(jp);
        Map<Integer,Integer> sources = new HashMap<>();
        for (int i = ch + 12; i < cn.capacity(); i += cn.getInt(i + 1) + 5) {
            if (cn.get(i) == 2 && cn.getInt(i + 9) == 0x40001) sources.put(cn.getInt(i + 5), i);
        }
        // CN media includes byte-identical copies of the three shared effects.
        // Keep Japanese BKHD language, events, actions and non-silent sound objects.
        cn.putInt(16, jp.getInt(16));
        ByteBuffer result = buffer(new byte[ch + jp.capacity() - jh]);
        result.put(cn.array(), 0, ch).put(jp.array(), jh, 12);
        int count = 0;
        for (int i = jh + 12; i < jp.capacity(); i += jp.getInt(i + 1) + 5) {
            if (jp.get(i) == 2 && jp.getInt(i + 9) == 0x650002) {
                Integer src = sources.get(jp.getInt(i + 5));
                if (src == null) throw new IOException("Missing matching dialogue");
                result.put(cn.array(), src, cn.getInt(src + 1) + 5);
                count++;
            } else result.put(jp.array(), i, jp.getInt(i + 1) + 5);
        }
        result.putInt(ch + 4, result.position() - ch - 8);
        file.seek(file.length());
        idx.putInt(pos + 8, result.position()).putInt(pos + 12, (int) file.getFilePointer());
        file.write(result.array(), 0, result.position());
        return count;
    }
    static void generate(File source, File temp) throws Exception {
        MessageDigest digest = MessageDigest.getInstance("SHA-256");
        byte[] block = new byte[262144];
        try (FileInputStream in = new FileInputStream(source);
             RandomAccessFile out = new RandomAccessFile(temp, "rw")) {
            out.setLength(0);
            int n;
            while ((n = in.read(block)) != -1) {
                digest.update(block, 0, n);
                out.write(block, 0, n);
            }
            if (!BASE.equals(EmbeddedResources.hex(digest.digest()))) throw new IOException("Unexpected voice source");
            out.seek(0);
            ByteBuffer idx = buffer(new byte[88 + 613 * 20]);
            out.readFully(idx.array());
            int matched = 0, changed = 0;
            for (int pos = 108; pos < idx.capacity(); pos += 20) {
                if (idx.getInt(pos + 16) != 2) continue;
                for (long id : BANKS) if (idx.getInt(pos) == (int) id) {
                    changed += append(out, idx, pos);
                    matched++;
                    break;
                }
            }
            if (matched != BANKS.length || changed != 375 || out.length() != SIZE)
                throw new IOException("Unexpected voice bank layout");
            out.seek(0);
            out.write(idx.array());
            out.getFD().sync();
            out.seek(0);
            while ((n = out.read(block)) != -1) digest.update(block, 0, n);
            if (!RESULT.equals(EmbeddedResources.hex(digest.digest()))) throw new IOException("Voice readback failed");
        }
    }
    static void install(File source) throws Exception {
        if (source.length() == SIZE) return; // Already verified by EmbeddedResources.
        File temp = new File(source.getParentFile(), ".b29-voice.part");
        try {
            generate(source, temp);
            android.system.Os.rename(temp.getAbsolutePath(), source.getAbsolutePath());
        } finally {
            if (temp.exists()) temp.delete();
        }
    }
}
