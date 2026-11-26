# Software

## Commands

Each command is one line sent to the Nano over the serial port, and gets exactly one reply line
(`OK ...` or `ERROR ...`). The API column is the method of the `Nano` class (`servidor/communication.py`)
that sends it.

| Nano | API | Info |
|---|---|---|
| `BAT` | `battery_status()` | Gets the battery state and voltage |
| `ESC` | `esc_state()` | Gets the ESC state: NONE, ARMING or ARMED |
| `POT` | `pot_reading()` | Gets the potentiometer reading (0..1023) |
| `BENCH` | `bench_state()` | Gets the bench state, the lock reason and the failed checks |
| `UNLOCK` | `bench_unlock()`<br>`wait_unlocked()` | Requests the unlock, then waits for the button (held 2 s) |
| `MOTOR` | `motor()`<br>`set_motor(percent)` | Reads / sets the throttle (%) |
| `MODE` | `mode()`<br>`set_mode(mode)` | Reads / sets who controls the throttle: POT or SERVER |
| `AIR` | `air_readings()` | Gets the air temperature, pressure and density (BMP280) |
| `THRUST` | `thrust_readings()` | Gets the thrust in gf and N (waits for the next load cell reading) |
| `TARE` | `tare_thrust_sensor()` | Sets the load cell zero (bench LOCKED, ~1 s) |
| `THRUST_OFFSET` | `thrust_offset()` | Gets the load cell zero (the last tare), in HX711 counts |
| `TONE` | `tone(freq, ms)` | Plays a tone on the buzzer |
| `STOP` | `stop()` | Motor to 0 % and bench locked |
| `PING` | — (heartbeat) | Server sign of life (sent automatically every 250 ms) |
| `HELP` | — | Lists all the commands (for manual use in the Monitor) |
