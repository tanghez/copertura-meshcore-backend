// wasi non ha le eccezioni C++: se manca memoria ci si ferma.
#include <cstdlib>
extern "C" void *__cxa_allocate_exception(unsigned long) { abort(); }
extern "C" void __cxa_throw(void *, void *, void (*)(void *)) { abort(); }
