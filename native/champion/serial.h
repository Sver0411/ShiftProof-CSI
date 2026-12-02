#ifndef SP_SERIAL_H
#define SP_SERIAL_H

#include <stddef.h>
#include <stdint.h>

typedef struct {
    uint64_t boot;
    uint32_t epoch;
    unsigned id;
    int label, adjudicated;
} sp_message;

typedef struct {
    unsigned length, discard;
    char line[64];
} sp_serial;

/* Parse REPLY,<boot>,<epoch>,<id>,<-1..3>,<0|1> followed by LF or CRLF. */
int sp_serial_byte(sp_serial *s, uint8_t byte, sp_message *out);
uint32_t sp_next_epoch(uint32_t epoch);
#endif
