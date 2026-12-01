#!/usr/bin/env python3
"""Reproduce exact original RNSID rotating equilibrium in full uniform grid."""
import array,hashlib,os,pathlib,subprocess,sys
root=pathlib.Path(sys.argv[1]).resolve()
os.chdir(root)
a=pathlib.Path('adapter');a.mkdir(exist_ok=True)
files={
'cctk.h':'''#pragma once
#include <stdio.h>
#include <stdlib.h>
#define CCTK_REAL double
#define CCTK_INT int
typedef struct {int cctk_lsh[3]; double *fields[23];} cGH;
#define CCTK_INFO(msg) do{fprintf(stderr,"%s\\n",msg);}while(0)
#define CCTK_WARN_PICKY 1
#define CCTK_WARN(n,msg) CCTK_INFO(msg)
#define CCTK_MyProc(gh) 0
#define CCTK_VERROR(...) do{fprintf(stderr,__VA_ARGS__);abort();}while(0)
''',
'cctk_Arguments.h':'''#define DECLARE_CCTK_ARGUMENTS \\
 double *gxx=cctkGH->fields[0],*gxy=cctkGH->fields[1],*gxz=cctkGH->fields[2],*gyy=cctkGH->fields[3],*gyz=cctkGH->fields[4],*gzz=cctkGH->fields[5], \\
 *kxx=cctkGH->fields[6],*kxy=cctkGH->fields[7],*kxz=cctkGH->fields[8],*kyy=cctkGH->fields[9],*kyz=cctkGH->fields[10],*kzz=cctkGH->fields[11], \\
 *alp=cctkGH->fields[12],*betax=cctkGH->fields[13],*betay=cctkGH->fields[14],*betaz=cctkGH->fields[15],*rho=cctkGH->fields[16],*eps=cctkGH->fields[17],*press=cctkGH->fields[18],*vel=cctkGH->fields[19],*w_lorentz=cctkGH->fields[22]; const int *cctk_lsh=cctkGH->cctk_lsh
''',
'cctk_Parameters.h':'''#define DECLARE_CCTK_PARAMETERS \\
 double rho_central=1.45005508082588245e-03,axes_ratio=9.76785587674022016e-01,A_diff=1.0,accuracy=1e-10,cf=1.0,RNS_atmo_tolerance=1e-5; int RNS_lmax=10; \\
 char eos_type[80]="tab",eos_file[256]="model_rnsid_crust.rns",rotation_type[80]="uniform",zero_shift[20]="no",recover_2Dmodel[20]="no",save_2Dmodel[20]="no",model2D_file[256]="unused.h5"
''',
'main.c':'''#include "cctk.h"
#include "rnsid.h"
#include <math.h>
int main(int argc,char **argv) {
 if(argc!=3)return 2;
 FILE *f=fopen(argv[1],"rb");if(!f)return 3;int n;if(fread(&n,sizeof n,1,f)!=1||n<1||n>3000000)return 4;
 double *xyz=malloc((size_t)n*3*sizeof(double)),*out=calloc((size_t)n*23,sizeof(double));if(!xyz||!out)return 5;
 if(fread(xyz,sizeof(double),(size_t)n*3,f)!=(size_t)n*3)return 6;fclose(f);
 cGH gh={{n,1,1},{0}}; for(int k=0;k<23;k++)gh.fields[k]=out+(size_t)n*k;
 double om,re,ri,m0,gc;Hydro_rnsid(&gh,xyz,xyz+n,xyz+2*n,100.,2.,1e-12,&om,&re,&ri,&m0,&gc);
 for(size_t k=0;k<(size_t)n*23;k++)if(!isfinite(out[k]))return 7;
 f=fopen(argv[2],"wb");if(!f)return 8; if(fwrite(out,sizeof(double),(size_t)n*23,f)!=(size_t)n*23)return 9;fclose(f);
 fprintf(stderr,"DIRECT_RNS_SAMPLE %d %.17g %.17g %.17g %.17g %.17g\\n",n,om,re,ri,m0,gc);return 0;
}
'''}
for name,s in files.items():(a/name).write_text(s)
subprocess.run(['tar','xz','-f','rnsid-source.tar.gz'],check=True)
src=pathlib.Path('arrangements/EinsteinInitialData/Hydro_RNSID/src')
s=(src/'rnsid.c').read_text()
assert '/evidence/mpa1_eos_omni_fixed.dat' in s
(a/'rnsid_standalone.c').write_text(s.replace('/evidence/mpa1_eos_omni_fixed.dat','mpa1_eos_omni_fixed.dat'))
subprocess.run(['h5cc','-O2','-Iadapter','-I'+str(src/'include'),str(a/'main.c'),str(a/'rnsid_standalone.c'),*[str(src/p) for p in ('equil.c','equil_util.c','rnsid_util.c','hdf5_save.c')],'-lm','-o','sample_rns'],check=True)
assert sys.byteorder=='little'
with open('points.bin','wb') as f:
    array.array('i',[65**3+64**3]).tofile(f)
    for axis in range(3):
        for c in (0,1):
            side=65-c
            array.array('d',(-24+.75*((x,y,z)[axis]+.5*c) for z in range(side) for y in range(side) for x in range(side))).tofile(f)
with open('direct.stdout','w') as o,open('direct.log','w') as e:
    subprocess.run(['./sample_rns','points.bin','direct.bin'],stdout=o,stderr=e,check=True)
log=pathlib.Path('direct.log').read_text()
row=[x for x in log.splitlines() if x.startswith('DIRECT_RNS_SAMPLE ')]
assert len(row)==1
_,n,om,re,ri,m0,gc=row[0].split()
assert int(n)==536769 and abs(float(om)-.010724707624215754)<1e-12 and abs(float(m0)-2.4141992841223829)<1e-9 and abs(float(re)-8.4867831949949633)<1e-9
p=pathlib.Path('direct.bin')
assert p.stat().st_size==23*536769*8
print(row[0],flush=True)
print('NATIVE_INPUT_SHA256',hashlib.file_digest(p.open('rb'),'sha256').hexdigest(),flush=True)
