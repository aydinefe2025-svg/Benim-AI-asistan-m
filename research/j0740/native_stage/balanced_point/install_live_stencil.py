"""Allow physically active evolved cells wherever both face stencils exist.
Initial representation and non-balanced execution keep their original gates.
"""
from pathlib import Path
import hashlib
import sys
base=Path(sys.argv[1])/'AsterX/src'
hdr=base/'j0740_dynamic'
here=Path(__file__).parent
def change(s,a,b):
    if s.count(a)!=1: raise ValueError('Incorrect pinned target: '+a)
    return s.replace(a,b)
f=hdr/'live_stencil.hpp'
assert not f.exists()
f.write_text((here/f.name).read_text().replace('namespace j0740 {','namespace j0740_dyn {'))
f=hdr/'whole_corner.hpp';s=f.read_text()
s=change(s,'#include "corner_source.hpp"','#include "corner_source.hpp"\n#include "live_stencil.hpp"')
s=change(s,'require(volume_selected(idx),"corner active exterior")','require(dynamic_stencil_supported(idx),"corner active cell touches unsupported physical boundary")')
f.write_text(s)
f=hdr/'full_stage.hpp';s=f.read_text()
s=change(s,'#include "cold_base.hpp"','#include "cold_base.hpp"\n#include "live_stencil.hpp"')
s=change(s,'*mode=nullptr){','*mode=nullptr,bool dynamic_stencil=false){')
s=change(s,'require(volume_selected(id),"active exterior needs dynamic boundary/storage integration")','require(dynamic_stencil&&mode ? dynamic_stencil_supported(id) : volume_selected(id), "active cell outside supported dynamic face stencil")')
f.write_text(s)
f=base/'native_dynamic.hxx';s=f.read_text()
s=change(s,'Ovalue(),&a.mode)','Ovalue(),&a.mode,balanced_point())')
s=change(s,'      p.table=whole_corner(','''      const char* capture=std::getenv("J0740_POINT_STAGE_CAPTURE");
      if(capture && std::strcmp(capture,"1")==0 && (a.sequence==3 || a.sequence==9)) {
        const char* dir=std::getenv("J0740_DYNAMIC_LEDGER_DIR");
        require(dir && std::filesystem::is_directory(dir),"point stage capture requires ledger directory");
        const auto path=std::filesystem::path(dir)/(std::to_string(a.sequence)+"_point_basis.bin");
        require(!std::filesystem::exists(path),"refuse overwrite point basis");
        std::ofstream dump(path,std::ios::binary);
        dump.write(reinterpret_cast<const char*>(a.s.vertex.data()),a.s.vertex.size()*sizeof(G16));
        dump.write(reinterpret_cast<const char*>(a.mode.data()),a.mode.size());
        dump.close();require(bool(dump),"point stage basis capture failed");
      }
      p.table=whole_corner(''')
f.write_text(s)
for f in (f,hdr/'full_stage.hpp',hdr/'whole_corner.hpp',hdr/'live_stencil.hpp'):
    print(f.name,hashlib.sha256(f.read_bytes()).hexdigest())
