import ghidra.app.script.GhidraScript;
import ghidra.program.model.address.*;
import ghidra.program.model.lang.*;
import ghidra.program.model.listing.*;
import ghidra.program.model.scalar.Scalar;
import java.util.*;

public class FieldRefs extends GhidraScript {
    @Override
    public void run() throws Exception {
        String[] args = getScriptArgs();
        Set<Long> targets = new HashSet<>();
        for (String a : args) targets.add(Long.parseLong(a.replace("0x", ""), 16));
        FunctionManager fm = currentProgram.getFunctionManager();
        InstructionIterator it = currentProgram.getListing().getInstructions(true);
        int n = 0;
        while (it.hasNext()) {
            Instruction ins = it.next();
            Address addr = ins.getAddress();
            if (addr.getOffset() < 0x140001000L || addr.getOffset() >= 0x14004d000L) continue;
            for (int op = 0; op < ins.getNumOperands(); op++) {
                Object[] objs = ins.getOpObjects(op);
                for (Object o : objs) {
                    if (o instanceof Scalar) {
                        long v = ((Scalar) o).getUnsignedValue();
                        if (targets.contains(v)) {
                            Function f = fm.getFunctionContaining(addr);
                            println(String.format("off=0x%x %s %s  in %s@%s", v, ins.getMnemonicString(), ins.toString(), f == null ? "?" : f.getName(), f == null ? "?" : f.getEntryPoint()));
                            n++;
                        }
                    }
                }
            }
            if (n > 400) break;
        }
        println("total " + n);
    }
}
