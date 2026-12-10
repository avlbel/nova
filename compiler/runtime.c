#include <stdio.h>
#include <stdlib.h>

/* Test device: one byte is one key. Keep the OS file offset at the next event. */
static char printable_names[95][2];

void nova_rt_init_io(void) {
    if (setvbuf(stdin, NULL, _IONBF, 0) != 0) {
        fputs("Nova: cannot configure keyboard input\n", stderr);
        exit(2);
    }
    for (int code = 32; code <= 126; ++code)
        printable_names[code - 32][0] = (char)code;
}

int nova_rt_read_key(void) {
    int code = getchar();
    if (code == 27 || (code >= 32 && code <= 126))
        return code;
    if (code == EOF)
        fputs(ferror(stdin) ? "Nova: keyboard input error\n" : "Nova: keyboard input closed\n", stderr);
    else
        fprintf(stderr, "Nova: unsupported key byte %d\n", code);
    exit(2);
}

const char *nova_rt_key_name(int code) {
    if (code == 27) return "Escape";
    if (code == 32) return "Space";
    return printable_names[code - 32];
}

void nova_rt_print_line(const char *text) {
    if (puts(text) == EOF || fflush(stdout) == EOF) {
        fputs("Nova: output error\n", stderr);
        exit(2);
    }
}

void nova_rt_audit_line(const char *text) {
    if (fprintf(stderr, "%s\n", text) < 0 || fflush(stderr) == EOF) {
        fputs("Nova: audit output error\n", stderr);
        exit(2);
    }
}
