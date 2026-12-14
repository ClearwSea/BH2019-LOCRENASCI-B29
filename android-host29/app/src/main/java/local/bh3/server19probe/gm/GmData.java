package local.bh3.server19probe.gm;

import android.content.Context;

import org.json.*;
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.util.*;

final class GmData {
    final JSONObject data;
    final GmCommands commands;
    JSONObject state = new JSONObject();
    final List<Runnable> observers = new ArrayList<>();
    final List<JSONObject> items, valkyries, slots, packs, storyChapters;
    final Map<Integer,JSONObject> byId=new HashMap<>();
    final JSONObject images, avatars, choices, roots;
    static JSONObject read(InputStream stream) throws IOException, JSONException {
        try (InputStream in=stream; ByteArrayOutputStream bytes=new ByteArrayOutputStream()) {
            byte[] buffer=new byte[8192];
            for(int n;(n=in.read(buffer))!=-1;) bytes.write(buffer,0,n);
            return new JSONObject(new String(bytes.toByteArray(),StandardCharsets.UTF_8).replaceFirst("^\uFEFF",""));
        }
    }

    GmData(Context context, GmCommands commands) throws IOException,JSONException {
        this.commands=commands;
        data=read(context.getAssets().open("prototype-data.json"));
        File runtime=new File(context.getFilesDir(),"runtime/gm-catalog.json");
        JSONObject live=runtime.isFile()?read(new FileInputStream(runtime)):null;
        items=objects(data.getJSONArray("catalog"));
        if(live!=null) {
            JSONObject liveItems=live.getJSONObject("items");
            Set<String> known=new HashSet<>();
            for(JSONObject item:items) {
                String id=item.optString("id");
                known.add(id);
                JSONObject row=liveItems.optJSONObject(id);
                item.put("saveOnly",row==null||!row.optBoolean("available"));
                if(row!=null) item.put("name",row.optString("name",item.optString("name")));
            }
            for(Iterator<String> ids=liveItems.keys();ids.hasNext();) {
                String id=ids.next();
                JSONObject row=liveItems.getJSONObject(id);
                if(known.contains(id)||row.optInt("root",Integer.parseInt(id))!=Integer.parseInt(id)) continue;
                String kind=row.optString("kind");
                boolean gear="武器".equals(kind)||"圣痕".equals(kind);
                items.add(new JSONObject(row.toString()).put("id",Integer.parseInt(id)).put("gear",gear)
                        .put("cat","服饰".equals(kind)?"服装":kind).put("saveOnly",!row.optBoolean("available")));
            }
        }
        valkyries=objects(data.getJSONArray("valkyries"));
        JSONObject shop=live==null?data.getJSONObject("shop"):live;
        slots=objects(shop.getJSONArray("slots")); choices=shop.getJSONObject("choices");
        packs=objects(data.getJSONArray("gmMaterialPacks"));
        JSONObject storyData=read(context.getAssets().open("story-data.json"));
        storyChapters=objects(storyData.optJSONArray("chapters"));
        images=data.getJSONObject("images"); avatars=data.getJSONObject("avatars"); roots=data.getJSONObject("gearRoots");
        for(JSONObject item:items) byId.put(item.getInt("id"),item);
    }
    static List<JSONObject> objects(JSONArray a) {
        List<JSONObject> rows=new ArrayList<>();
        if(a==null) return rows;
        for(int i=0;i<a.length();i++) rows.add(a.optJSONObject(i));
        return rows;
    }
    String icon(JSONObject row,boolean avatar) {
        if(row==null) return "";
        if(avatar) {
            JSONObject info=avatars.optJSONObject(row.optString("id"));
            return info==null?"":info.optString("icon");
        }
        return row.optString("icon",images.optString(row.optString("name")));
    }
    JSONObject choice(JSONObject slot) { return choices.optJSONObject(slot.optString("group")); }
    String target(JSONObject slot) {
        String initial=slot.optString("default");
        if(initial.isEmpty()) {
            Iterator<String> keys=choice(slot).keys();
            for(int i=0;i<=slot.optInt("index")&&keys.hasNext();i++) initial=keys.next();
        }
        return section("slots").optString(slot.optString("key"),initial);
    }
    JSONObject section(String key) {
        JSONObject section=state.optJSONObject(key);
        return section==null?new JSONObject():section;
    }
    void accept(JSONObject reply) {
        state=reply;
        JSONObject shop=reply.optJSONObject("shop");
        if(shop!=null) {
            slots.clear(); slots.addAll(objects(shop.optJSONArray("slots")));
            JSONObject fresh=shop.optJSONObject("choices");
            if(fresh!=null) {
                List<String> keys=new ArrayList<>(); choices.keys().forEachRemaining(keys::add);
                for(String key:keys) choices.remove(key);
                fresh.keys().forEachRemaining(key->{try { choices.put(key,fresh.opt(key)); }
                    catch(JSONException error) { throw new IllegalArgumentException(error); }});
            }
        }
        for(Runnable observer:observers) observer.run();
    }
    void refresh() { commands.send(GmCommands.command("state"),this::accept); }
    int unlock(String mode) { return data.optJSONObject("gmUnlockLevels").optInt(mode); }

    long grantLimit(JSONObject item,long owned) {
        int limit=item.optInt("limit");
        return limit<=0?9999:Math.max(0,Math.min(9999,limit-owned));
    }
}

