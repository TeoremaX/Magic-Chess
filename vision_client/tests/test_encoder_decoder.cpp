#include "../firmware/encoder_sound_ble/encoder_decoder.h"
#include <cassert>
int main(){
  EncoderDecoder e;
  e.last=3;assert(!e.update(2));assert(!e.update(0));assert(!e.update(1));assert(e.update(3)==-1);
  assert(!e.update(1));assert(!e.update(0));assert(!e.update(2));assert(e.update(3)==1);
  // Contact bounce cancels instead of counting twice.
  assert(!e.update(2));assert(!e.update(3));assert(!e.update(2));assert(!e.update(0));assert(!e.update(1));assert(e.update(3)==-1);
  assert(!e.update(0));assert(e.illegal==1);assert(e.partial==0);
  e.edgesPerClick=2;assert(!e.update(1));assert(e.update(3)==-1);
  e.direction=-1;assert(!e.update(1));assert(e.update(0)==-1);
}
