cache = 0x5ab4000;
resume = 0x26ed5fb;
SECTIONS { . = 0x5ab5200; .text : { *(.text) } /DISCARD/ : { *(.comment) *(.note*) } }
