#pragma once
#include "cartdump.h"

void cartbus_init(void);
void cartbus_power(int on);
int cartbus_inserted(void);
cart_bus_t cartbus_get(void);
