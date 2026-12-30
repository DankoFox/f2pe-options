#!/usr/bin/env python3
"""Survey the imported Ghidra project: xrefs to key strings, imports, sections."""
import pyghidra

pyghidra.start()
proj = pyghidra.open_project('work/ghidra', 'F2PE')

def dump(program, df):
    print('PROGRAM', program.getName())
    from ghidra.program.model.symbol import RefType
    from ghidra.program.model.address import Address
    fm = program.getFunctionManager()
    print('functions:', fm.getFunctionCount())
    mem = program.getMemory()
    for b in mem.getBlocks():
        print('block', b.getName(), b.getStart(), b.getEnd(), 'exec' if b.isExecute() else 'noexec', 'size', b.getSize())

    # strings referencing get key data
    listing = program.getListing()
    st = program.getSymbolTable()
    addr = program.getAddressFactory().getDefaultAddressSpace().getAddress(0x14004e7b8)
    print('\naddress 0x14004e7b8 listing:', listing.getCodeUnitAt(addr) if addr else None)
    refs = program.getReferenceManager().getReferencesTo(addr)
    for r in refs:
        print('xref', r.getFromAddress(), r.getReferenceType())
        f = fm.getFunctionContaining(r.getFromAddress())
        if f:
            print('   in func', f.getName(), f.getEntryPoint())

    # find defined strings matching keywords
    def find_str(sub):
        out = []
        it = listing.getDefinedData(True)
        n = 0
        for d in it:
            n += 1
            v = d.getValue()
            if v is not None and sub in str(v).lower():
                out.append((d.getAddress(), str(v)[:80]))
        return out
    for kw in ['get key data', 'skystar', 'updatefor', 'devid']:
        hits = find_str(kw)
        print(f'\nstrings containing {kw!r}: {len(hits)}')
        for a, s in hits[:10]:
            print('  ', a, repr(s))
            for r in program.getReferenceManager().getReferencesTo(a):
                f = fm.getFunctionContaining(r.getFromAddress())
                print('       xref from', r.getFromAddress(), 'func', f and f.getName())

    # imports
    print('\nimports (hid related):')
    for ext in program.getExternalManager().getExternalFunctions():
        name = ext.getName()
        if 'hid' in name.lower() or 'Hid' in name:
            print('  ', name, ext.getExternalLocation())

pyghidra.walk_programs(proj, dump)
proj.close()
