package local.bh3.server19probe.editor;

import android.app.Activity;
import android.app.AlertDialog;
import android.os.Handler;
import android.os.Looper;
import android.text.InputType;
import android.util.Log;
import android.widget.EditText;
import android.widget.Toast;
import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import org.json.JSONArray;
import org.json.JSONObject;

public final class EditorSession {
    public interface Backend {
        JSONArray sources() throws Exception;
        JSONObject load(String sourceId) throws Exception;
        JSONObject create(long uid, String kind) throws Exception;
        JSONObject apply(JSONObject account, JSONObject operation) throws Exception;
        void save(JSONObject account) throws Exception;
        void close() throws Exception;
    }

    private final Activity activity;
    private final Backend backend;
    private final Runnable exit;
    private final ExecutorService worker = Executors.newSingleThreadExecutor();
    private final Handler main = new Handler(Looper.getMainLooper());
    private final ArrayDeque<JSONObject> undo = new ArrayDeque<>();
    private final ArtCache artwork;
    private Editor editor;
    private JSONObject account, saved;
    private boolean newSave, busy, closed;
    private AlertDialog loading;

    public EditorSession(Activity activity, Backend backend, Runnable exit) {
        this.activity=activity;
        this.backend=backend;
        this.exit=exit;
        artwork=new ArtCache(activity);
    }

    public void show() { sources(); }
    public void render() {
        if(editor!=null && !closed) editor.syncAll();
    }

    void sources() {
        if(dirty()) {
            new AlertDialog.Builder(activity).setTitle("放弃修改并切换存档？")
                .setNegativeButton("继续编辑",null)
                .setPositiveButton("选择存档",(dialog,button)->chooseSources()).show();
        } else chooseSources();
    }

    private void chooseSources() {
        run("读取存档列表",backend::sources,rows->{
            List<String> names=new ArrayList<>();
            List<String> ids=new ArrayList<>();
            for(JSONObject row:SaveModel.list(rows)) {
                names.add(row.optString("title"));
                ids.add(row.optString("id"));
            }
            names.add("新建满级存档");
            names.add("新建开荒存档 · 含首登引导");
            names.add("新建开荒存档 · 跳过首登引导");
            new AlertDialog.Builder(activity).setTitle("选择存档")
                .setItems(names.toArray(new String[0]),(dialog,index)->{
                    if(index<ids.size()) open(names.get(index),false,()->backend.load(ids.get(index)));
                    else template(names.get(index),new String[]{"full_level","starter_first_login","starter"}[index-ids.size()]);
                }).setNegativeButton("返回",(dialog,button)->{if(editor==null) finish();})
                .setOnCancelListener(dialog->{if(editor==null) finish();}).show();
        });
    }

    private void template(String title,String kind) {
        EditText uid=new EditText(activity);
        uid.setInputType(InputType.TYPE_CLASS_NUMBER);
        uid.setHint("舰长编号");
        if(account!=null) uid.setText(account.optString("uid"));
        AlertDialog dialog=new AlertDialog.Builder(activity).setTitle(title).setView(uid)
            .setNegativeButton("返回",(view,button)->{if(editor==null) chooseSources();})
            .setPositiveButton("新建存档",null)
            .setOnCancelListener(view->{if(editor==null) chooseSources();}).create();
        dialog.setOnShowListener(view->dialog.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener(button->{
            long id;
            try { id=Long.parseLong(uid.getText().toString()); }
            catch(NumberFormatException error) { id=0; }
            if(id<1 || id>SaveModel.UINT) { uid.setError("输入 1–4294967295 的整数"); return; }
            final long identity=id;
            dialog.dismiss();
            open(title,true,()->backend.create(identity,kind));
        }));
        dialog.show();
    }

    private void open(String title,boolean created,Task<JSONObject> load) {
        run(created?"新建存档":"读取存档",load,result->{
            Editor next=new Editor(activity,artwork,this,result,title);
            account=result.getJSONObject("account");
            saved=account;
            newSave=created;
            undo.clear();
            editor=next;
            editor.syncAll();
            activity.setContentView(editor.root);
        });
    }

    boolean dirty() { return newSave || (editor!=null && !editor.model.changes().isEmpty()); }

    void edit(String label,Runnable commit) {
        if(busy || closed) return;
        SaveModel model=editor.model;
        JSONObject before=model.current;
        model.current=SaveModel.copy(before);
        try {
            commit.run();
            apply(label,AccountView.operations(model,before,model.current));
        } catch(Exception error) { failure("修改存档",error); }
        finally { model.current=before; }
    }

    void apply(String label,List<JSONObject> operations) {
        if(operations.isEmpty()) return;
        JSONObject before=account;
        run("修改存档",()->{
            JSONObject result=before;
            java.util.Map<Integer,Integer> allocated=new java.util.HashMap<>();
            for(JSONObject pending:operations) {
                JSONObject operation=SaveModel.copy(pending);
                int ref=operation.optInt("new_slot_ref");
                operation.remove("new_slot_ref");
                if("equipment_equip".equals(operation.optString("op"))) {
                    Integer actual=allocated.get(operation.optInt("unique_id"));
                    if(actual!=null) operation.put("unique_id",actual);
                }
                java.util.Set<Integer> previous=ref==0?null:AccountView.equipmentIds(result);
                result=backend.apply(result,operation);
                if(previous!=null) {
                    java.util.Set<Integer> added=AccountView.equipmentIds(result);
                    added.removeAll(previous);
                    if(added.size()!=1) throw new IllegalStateException("Expected one new equipment instance");
                    allocated.put(ref,added.iterator().next());
                }
            }
            return result;
        },result->{
            SaveModel model=editor.model;
            JSONObject projection=AccountView.project(model,result,model.current.optString("name"));
            if(result.toString().equals(before.toString())) return;
            if(undo.size()==5) undo.removeFirst();
            undo.addLast(before);
            account=result;
            editor.model.accept(label,projection);
            editor.syncAll();
        });
    }

    boolean undo() {
        if(busy || undo.isEmpty() || !editor.model.undo()) return false;
        account=undo.removeLast();
        return true;
    }

    void discard() {
        account=saved;
        undo.clear();
        editor.model.open(editor.model.saved);
        if(newSave) chooseSources();
    }

    void save() {
        if(!dirty()) return;
        JSONObject snapshot=account;
        run("保存存档",()->{backend.save(snapshot); return snapshot;},committed->{
            newSave=false;
            saved=committed;
            undo.clear();
            editor.model.saved=AccountView.project(editor.model,committed,"当前存档");
            editor.model.open(editor.model.saved);
            editor.syncAll();
            Toast.makeText(activity,"存档已保存",Toast.LENGTH_SHORT).show();
        });
    }

    public void close() {
        if(closed || busy) return;
        if(editor!=null && editor.back()) return;
        if(!dirty()) { finish(); return; }
        new AlertDialog.Builder(activity).setTitle("放弃未保存的修改？")
            .setNegativeButton("继续编辑",null).setPositiveButton("放弃修改",(dialog,button)->finish()).show();
    }

    private void finish() { destroy(); exit.run(); }

    public void destroy() {
        if(closed) return;
        closed=true;
        if(loading!=null) loading.dismiss();
        artwork.close();
        worker.execute(()->{
            try { backend.close(); }
            catch(Exception error) { Log.e("SaveEditor","Close failed",error); }
        });
        worker.shutdown();
    }

    private interface Task<T> { T run() throws Exception; }
    private interface Result<T> { void receive(T result) throws Exception; }

    private <T> void run(String action,Task<T> task,Result<T> done) {
        if(busy || closed) return;
        busy=true;
        loading=new AlertDialog.Builder(activity).setMessage("正在"+action+"…").setCancelable(false).show();
        worker.execute(()->{
            try {
                T result=task.run();
                main.post(()->{
                    if(closed) return;
                    complete();
                    try { done.receive(result); }
                    catch(Exception error) { failure(action,error); }
                });
            } catch(Exception error) {
                main.post(()->{
                    if(closed) return;
                    complete();
                    failure(action,error);
                });
            }
        });
    }

    private void complete() {
        loading.dismiss();
        loading=null;
        busy=false;
    }

    private void failure(String action,Exception error) {
        Log.e("SaveEditor",action,error);
        String reason = error.getMessage();
        new AlertDialog.Builder(activity).setTitle(action+"失败")
            .setMessage(reason == null || reason.isEmpty() ? "请重试。" : reason)
            .setPositiveButton("返回",(dialog,button)->{if(editor==null) finish();})
            .setOnCancelListener(dialog->{if(editor==null) finish();}).show();
    }
}
