import ghidra.app.script.GhidraScript;
import ghidra.app.decompiler.*;
import ghidra.program.model.address.*;
import ghidra.program.model.listing.*;
import ghidra.program.model.symbol.*;
import java.io.*;

public class Dump extends GhidraScript {
    @Override
    public void run() throws Exception {
        FunctionManager fm = currentProgram.getFunctionManager();
        AddressSpace sp = currentProgram.getAddressFactory().getDefaultAddressSpace();
        DecompInterface di = new DecompInterface();
        di.openProgram(currentProgram);
        DecompileOptions opts = new DecompileOptions();
        di.setOptions(opts);
        String[] args = getScriptArgs();
        for (String arg : args) {
            long va = Long.parseLong(arg.replace("0x", ""), 16);
            Address a = sp.getAddress(va);
            Function f = fm.getFunctionContaining(a);
            if (f == null) {
                println("=== FUNC@" + arg + " : no function ===");
                continue;
            }
            println("=== FUNC " + f.getName() + " @ " + f.getEntryPoint() + " (size " + f.getBody().getNumAddresses() + ") ===");
            // callers
            for (Reference r : currentProgram.getReferenceManager().getReferencesTo(f.getEntryPoint())) {
                Function cf = fm.getFunctionContaining(r.getFromAddress());
                println("  CALLER " + r.getFromAddress() + " " + r.getReferenceType() + " in " + (cf == null ? "?" : cf.getName() + "@" + cf.getEntryPoint()));
            }
            // callees
            for (Function c : f.getCalledFunctions(monitor)) {
                println("  CALLEE " + c.getName() + "@" + c.getEntryPoint());
            }
            DecompileResults res = di.decompileFunction(f, 60, monitor);
            if (res != null && res.decompileCompleted()) {
                println(res.getDecompiledFunction().getC());
            } else {
                println("  DECOMP FAILED: " + (res == null ? "null" : res.getErrorMessage()));
            }
            println("=== END ===");
        }
        di.dispose();
    }
}
