import ghidra.app.script.GhidraScript;
import ghidra.program.model.address.*;
import ghidra.program.model.listing.*;

public class ListFuncs extends GhidraScript {
    @Override
    public void run() throws Exception {
        String[] args = getScriptArgs();
        long lo = Long.parseLong(args[0].replace("0x", ""), 16);
        long hi = Long.parseLong(args[1].replace("0x", ""), 16);
        FunctionManager fm = currentProgram.getFunctionManager();
        int n = 0;
        for (Function f : fm.getFunctions(true)) {
            long ea = f.getEntryPoint().getOffset();
            if (ea >= lo && ea < hi) {
                println(String.format("%s size=%d %s", f.getName(), f.getBody().getNumAddresses(), f.getEntryPoint()));
                n++;
            }
        }
        println("total " + n);
    }
}
