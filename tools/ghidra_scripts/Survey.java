import ghidra.app.script.GhidraScript;
import ghidra.program.model.address.*;
import ghidra.program.model.listing.*;
import ghidra.program.model.symbol.*;
import ghidra.program.model.mem.*;
import ghidra.program.model.scalar.*;
import ghidra.program.model.data.*;

public class Survey extends GhidraScript {
    @Override
    public void run() throws Exception {
        FunctionManager fm = currentProgram.getFunctionManager();
        println("FUNCTIONS: " + fm.getFunctionCount());
        Memory mem = currentProgram.getMemory();
        for (MemoryBlock b : mem.getBlocks()) {
            println("BLOCK " + b.getName() + " " + b.getStart() + "-" + b.getEnd() + " exec=" + b.isExecute() + " size=" + b.getSize());
        }
        AddressSpace sp = currentProgram.getAddressFactory().getDefaultAddressSpace();
        Address a = sp.getAddress(0x14004e7b8L);
        println("get-key-data addr: " + a);
        for (Reference r : currentProgram.getReferenceManager().getReferencesTo(a)) {
            Function f = fm.getFunctionContaining(r.getFromAddress());
            println("XREF " + r.getFromAddress() + " " + r.getReferenceType() + " func=" + (f == null ? "null" : f.getName() + "@" + f.getEntryPoint()));
        }
        // scan all instructions for scalar 0x9e3779b9 or 0xedb88320
        println("--- constant scan ---");
        InstructionIterator ii = currentProgram.getListing().getInstructions(true);
        int n = 0;
        while (ii.hasNext()) {
            Instruction ins = ii.next();
            for (int i = 0; i < ins.getNumOperands(); i++) {
                Object[] objs = ins.getOpObjects(i);
                for (Object o : objs) {
                    if (o instanceof Scalar) {
                        long v = ((Scalar) o).getUnsignedValue();
                        if (v == 0x9e3779b9L || v == 0xedb88320L || v == 0x9E3779B9L) {
                            println("CONST " + ins.getAddress() + " : " + ins + " in func " + (fm.getFunctionContaining(ins.getAddress()) != null ? fm.getFunctionContaining(ins.getAddress()).getName() : "?"));
                            n++;
                        }
                    }
                }
            }
        }
        println("constant scan hits: " + n);
        // imports involving hid
        println("--- external functions ---");
        SymbolTable st = currentProgram.getSymbolTable();
        for (Symbol s : st.getExternalSymbols()) {
            String nm = s.getName();
            if (nm.toLowerCase().contains("hid")) println("EXT " + nm);
        }
        // defined strings containing keywords
        println("--- strings ---");
        DataIterator di = currentProgram.getListing().getDefinedData(true);
        while (di.hasNext()) {
            Data d = di.next();
            Object v = d.getValue();
            if (v instanceof String) {
                String sv = (String) v;
                String low = sv.toLowerCase();
                if (low.contains("get key") || low.contains("skystar") || low.contains("updatefor") || low.contains("devid")) {
                    println("STR " + d.getAddress() + " " + sv.replace("\n", "\\n").substring(0, Math.min(60, sv.length())));
                    for (Reference r : currentProgram.getReferenceManager().getReferencesTo(d.getAddress())) {
                        Function f = fm.getFunctionContaining(r.getFromAddress());
                        println("   ref from " + r.getFromAddress() + " func=" + (f == null ? "null" : f.getName() + "@" + f.getEntryPoint()));
                    }
                }
            }
        }
    }
}
