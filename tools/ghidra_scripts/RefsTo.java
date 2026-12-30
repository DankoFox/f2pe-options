import ghidra.app.script.GhidraScript;
import ghidra.program.model.address.*;
import ghidra.program.model.listing.*;
import ghidra.program.model.symbol.*;

public class RefsTo extends GhidraScript {
    @Override
    public void run() throws Exception {
        FunctionManager fm = currentProgram.getFunctionManager();
        AddressSpace sp = currentProgram.getAddressFactory().getDefaultAddressSpace();
        for (String arg : getScriptArgs()) {
            long va = Long.parseLong(arg.replace("0x", ""), 16);
            Address a = sp.getAddress(va);
            println("REFS to " + a + " :");
            int n = 0;
            for (Reference r : currentProgram.getReferenceManager().getReferencesTo(a)) {
                Function f = fm.getFunctionContaining(r.getFromAddress());
                println("  from " + r.getFromAddress() + " " + r.getReferenceType() + " func=" + (f == null ? "?" : f.getName() + "@" + f.getEntryPoint()));
                n++;
            }
            println("  total " + n);
        }
    }
}
