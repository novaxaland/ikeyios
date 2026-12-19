CC ?= gcc
CFLAGS ?= -std=c11 -Wall -Wextra -Werror -O1 -fsanitize=address,undefined -g
SRC = ../src/ib_protocol.c ../src/ib_tap.c test_protocol.c

test: test_protocol
	./test_protocol

test_protocol: $(SRC) ../src/ib_protocol.h ../src/ib_tap.h
	$(CC) $(CFLAGS) -o $@ $(SRC)

clean:
	rm -f test_protocol main_check_s3 main_check_esp32 *.o

.PHONY: test clean

# Compile main.cpp against stand-ins that copy the real library signatures.
# This catches type errors in our own code; the real build is `pio run` (see CI).
compile-check:
	gcc -std=c11 -c ../src/ib_protocol.c -o ib_protocol.o
	gcc -std=c11 -c ../src/ib_tap.c -o ib_tap.o
	g++ -std=gnu++17 -Wall -Wextra -Werror -Wno-unused-parameter -Imocks -I../src -DIB_HAS_USB_HID=1 -DIB_BOARD=\"esp32s3\" \
	    ../src/main.cpp mocks/mock_main.cpp ib_protocol.o ib_tap.o -o main_check_s3 && ./main_check_s3
	g++ -std=gnu++17 -Wall -Wextra -Werror -Wno-unused-parameter -Imocks -I../src -DIB_HAS_USB_HID=0 \
	    ../src/main.cpp mocks/mock_main.cpp ib_protocol.o ib_tap.o -o main_check_esp32 && ./main_check_esp32
	@echo "firmware compile check passed (both boards)"

.PHONY: compile-check
