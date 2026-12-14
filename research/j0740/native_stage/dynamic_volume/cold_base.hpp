#pragma once
#include "live_grid_stage.hpp"
#include <iostream>
#include <iomanip>
namespace j0740 {
// Exact cold atmosphere specialization on the live stage geometry.
inline constexpr int N=64,NC=N*N*N,NF=(N+1)*N*N;
struct Basis {double l[16][4]{},d[16][4]{};Basis(int off,bool f){auto r=rule(f);for(size_t i=0;i<r.x.size();++i)for(int j=0;j<4;++j){double den=1,p=1,der=0;for(int k=0;k<4;++k)if(k!=j){den*=j-k;p*=r.x[i]-k-off;double v=1;for(int z=0;z<4;++z)if(z!=j&&z!=k)v*=r.x[i]-z-off;der+=v;}l[i][j]=p/den;d[i][j]=der/den/.75;}}};
inline int off(int x){return x==0?0:x==63?-2:-1;}
inline I3 idof(int n){return {n%N,n/N%N,n/(N*N)};}
inline int faceidx(I3 id,int d){return id[d]+(N+1)*(id[(d+1)%3]+N*id[(d+2)%3]);}
struct Cold {double r,eps,p;};
inline V7 coldface(const Snapshot&s,I3 lo,int d,const Basis* bs,const std::vector<double>&w,Cold c){int a=(d+1)%3,b=(d+2)%3,oa=off(lo[a]),ob=off(lo[b]);auto&X=bs[oa+2];auto&Y=bs[ob+2];G16 st[4][4],tmp[16][4]{};for(int i=0;i<4;++i)for(int j=0;j<4;++j){I3 v=lo;++v[d];v[a]+=oa+i;v[b]+=ob+j;st[i][j]=s.vert(v);}for(int i=0;i<16;++i)for(int j=0;j<4;++j)for(int k=0;k<4;++k)for(int t=0;t<10;++t)tmp[i][j][t]+=X.l[i][k]*st[k][j][t];V7 out{};for(int i=0;i<16;++i)for(int j=0;j<16;++j){G16 v{};for(int k=0;k<4;++k)for(int t=0;t<10;++t)v[t]+=Y.l[j][k]*tmp[i][k][t];auto [mu,gi]=inverse(symmetric(v.data()+4));require(v[0]>0,"lapse");double D=mu*c.r;V7 f{-v[1+d]*D,0,0,0,-v[1+d]*D*c.eps,0,-.5*v[1+d]*D};f[d+1]=v[0]*mu*c.p;for(int t=0;t<7;++t)out[t]+=w[i]*w[j]*f[t];}return out;}
inline V7 coldsource(const Snapshot&s,I3 id,const Basis*bs,const std::vector<double>&w,Cold c,double& measure){measure=0;int Q=w.size();int ox=off(id[0]),oy=off(id[1]),oz=off(id[2]);auto&X=bs[ox+2];auto&Y=bs[oy+2];auto&Z=bs[oz+2];G16 st[4][4][4],x[16][4][4]{},xd[16][4][4]{},xy[16][16][4]{},xx[16][16][4]{},yy[16][16][4]{};for(int i=0;i<4;++i)for(int j=0;j<4;++j)for(int k=0;k<4;++k)st[i][j][k]=s.vert({id[0]+ox+i,id[1]+oy+j,id[2]+oz+k});for(int i=0;i<Q;++i)for(int j=0;j<4;++j)for(int k=0;k<4;++k)for(int z=0;z<4;++z)for(int t=0;t<16;++t){x[i][j][k][t]+=X.l[i][z]*st[z][j][k][t];xd[i][j][k][t]+=X.d[i][z]*st[z][j][k][t];}for(int i=0;i<Q;++i)for(int j=0;j<Q;++j)for(int k=0;k<4;++k)for(int z=0;z<4;++z)for(int t=0;t<16;++t){xy[i][j][k][t]+=Y.l[j][z]*x[i][z][k][t];xx[i][j][k][t]+=Y.l[j][z]*xd[i][z][k][t];yy[i][j][k][t]+=Y.d[j][z]*x[i][z][k][t];}V7 out{};for(int i=0;i<Q;++i)for(int j=0;j<Q;++j)for(int k=0;k<Q;++k){G16 v{},a{},b{},cc{};for(int z=0;z<4;++z)for(int t=0;t<16;++t){v[t]+=Z.l[k][z]*xy[i][j][z][t];a[t]+=Z.l[k][z]*xx[i][j][z][t];b[t]+=Z.l[k][z]*yy[i][j][z][t];cc[t]+=Z.d[k][z]*xy[i][j][z][t];}auto [mu,gi]=inverse(symmetric(v.data()+4));require(v[0]>0,"lapse");double ww=w[i]*w[j]*w[k];measure+=ww*mu;const G16* dd[]={&a,&b,&cc};for(int d=0;d<3;++d)out[d+1]+=ww*mu*(-c.r*(1+c.eps)*(*dd[d])[0]+.5*v[0]*c.p*contract(gi,symmetric(dd[d]->data()+4)));out[4]+=ww*mu*v[0]*c.p*contract(gi,symmetric(v.data()+10));}return out;}

}
