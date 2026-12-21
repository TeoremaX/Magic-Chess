#include "../firmware/encoder_sound_ble/encoder_decoder.h"
#include <cassert>
#include <initializer_list>
int main(){
  EncoderDecoder e;
  e.last=3;assert(!e.update(2));assert(!e.update(0));assert(!e.update(1));assert(e.update(3)==-1);
  assert(!e.update(1));assert(!e.update(0));assert(!e.update(2));assert(e.update(3)==1);
  // Contact bounce cancels instead of counting twice.
  assert(!e.update(2));assert(!e.update(3));assert(!e.update(2));assert(!e.update(0));assert(!e.update(1));assert(e.update(3)==-1);
  assert(!e.update(0));assert(e.illegal==1);assert(e.partial==0);
  e.edgesPerClick=2;assert(!e.update(1));assert(e.update(3)==-1);
  e.direction=-1;assert(!e.update(1));assert(e.update(0)==-1);
  // Many physical detents in both directions, including contact bounce.
  EncoderDecoder full;
  int clockwise=0,counter=0;
  for(int i=0;i<1000;++i){
    assert(full.update(2)==0);assert(full.update(3)==0); // bounce
    for(auto ab:{2,0,1,3})clockwise+=full.update(ab);
  }
  for(int i=0;i<1000;++i)
    for(auto ab:{1,0,2,3})counter+=full.update(ab);
  assert(clockwise==-1000 && counter==1000 && full.clicks==2000 && full.illegal==0);
}
