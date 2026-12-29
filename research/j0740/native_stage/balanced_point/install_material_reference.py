"""Optional J0740 Einstein-source reconstruction reference transport.
Does not freeze matter evolution, metric, source tensor, or fluid flux.
"""
from pathlib import Path
import sys,hashlib
root=Path(sys.argv[1])/'AsterX/src'
h=root/'j0740_dynamic'
def change(s,a,b):
 if s.count(a)!=1: raise ValueError('Incorrect target: '+a)
 return s.replace(a,b)
files=[]
p=h/'material_reference.hpp';assert not p.exists()
p.write_text(Path(__file__).with_name(p.name).read_text().replace('namespace j0740 {','namespace j0740_dyn {')); files.append(p)
p=h/'whole_corner.hpp';s=p.read_text()
s=change(s,'#include "live_stencil.hpp"','#include "live_stencil.hpp"\n#include "material_reference.hpp"')
s=change(s,'double C,double om){','double C,double om,const Snapshot* material=nullptr){')
s=change(s,'   auto c=make_cell(s,idof(n),ref,rules,true);','   auto c=make_cell(s,idof(n),ref,rules,true);\n   if(material)apply_material_reference(c,*material,ref,rules,idof(n));')
s=change(s,'  const auto start=c.points.size();','  const auto start=c.points.size();')
s=change(s,'  auto p=mode[n]==3?','  if(material)apply_material_reference(c,*material,ref,rules,id);\n  auto p=mode[n]==3?')
s=change(s,'   if(dot(x,x)<11.5*11.5&&ref.ref(g,x)[0]>1.00001e-12*g.mu)++out.hotsurface;', '''   if(dot(x,x)<11.5*11.5) {
     V u{};
     if(material) {
       const auto &m=material->vertex[n];Geometry a{};a.alpha=m[0];a.beta={m[1],m[2],m[3]};a.g=symmetric(m.data()+4);
       auto v=inverse(a.g);a.mu=v.first;a.gi=v.second;
       u=transport_cold_reference(ref,a,g,x);
     } else u=ref.ref(g,x);
     if(u[0]>1.00001e-12*g.mu)++out.hotsurface;
   }''')
p.write_text(s);files.append(p)
p=root/'native_dynamic.hxx';s=p.read_text()
s=change(s,'  CornerTable table;','  CornerTable table;\n  std::unique_ptr<Snapshot> material;')
s=change(s,'      p.table=whole_corner(*a.eos,a.s,a.mode,Cvalue(),Ovalue());', '''      const char* transport=std::getenv("J0740_TRANSPORT_MATERIAL_REF");
      const bool enabled=transport && std::strcmp(transport,"1")==0;
      if(enabled && !p.material) {
        require(a.sequence==1 && cctk_iteration==0 && cctk_time==0.,"material reference requires original initial data");
        p.material=std::make_unique<Snapshot>();
        p.material->vertex=a.s.vertex;
        p.material->refine=a.s.refine;
      }
      p.table=whole_corner(*a.eos,a.s,a.mode,Cvalue(),Ovalue(),enabled?p.material.get():nullptr);
      if(enabled) CCTK_VINFO("J0740_MATERIAL_REFERENCE seq=%zu current volume and metric retained",a.sequence);''')
p.write_text(s);files.append(p)
for p in files:print(p.name,hashlib.sha256(p.read_bytes()).hexdigest())
