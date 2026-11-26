// Teste do sensor de corrente ACS712-30A (Keyestudio KS0185: 5V, G, OUT -> A3).
// Mostra 5 linhas por segundo:  ms, bateria (0/1), leitura em bruto (0..1023), volts no A3, diferença ao zero (mV), corrente (A)
//
// A coluna "bateria" vem do D6 (o fio do BEC do ESC, o mesmo do firmware): 1 = bateria ligada ao ESC.
// No arranque mede o ZERO (a saída sem corrente): a bateria tem de estar DESLIGADA nos primeiros 2 s.
// Cada leitura é a média durante 20 ms (um ciclo dos 50 Hz da rede): a interferência da rede anula-se.
//
// ATENÇÃO: substitui o firmware do banco no Nano (o motor não roda com este sketch). No fim: Update Firmware.
//   arduino-cli compile --fqbn arduino:avr:nano:cpu=atmega328old --upload -p /dev/serial/by-id/usb-1a86_USB2.0-Serial-if00-port0 tests/current_sensor
//   arduino-cli monitor -p /dev/serial/by-id/usb-1a86_USB2.0-Serial-if00-port0 -c baudrate=115200

const int PIN_CORRENTE = A3;
const int PIN_BATERIA = 6;            // o PIN_BAT_DETECT do pins.h
const float VREF = 4.64;              // tensão real do 5V do Nano (a mesma do pins.h)
const unsigned long JANELA_US = 20000; // média durante 20 ms = 1 ciclo dos 50 Hz
const float MV_POR_AMPERE = 66.0;     // ACS712-30A: 66 mV por ampere

float zeroVolts = 0;

// Média das leituras do A3 durante JANELA_US, em contagens (0..1023)
float lerBruto() {
    long soma = 0;
    long n = 0;
    unsigned long inicio = micros();
    while (micros() - inicio < JANELA_US) {
        soma += analogRead(PIN_CORRENTE);
        n++;
    }
    return soma / (float)n;
}

void setup() {
    Serial.begin(115200);
    pinMode(PIN_BATERIA, INPUT);
    analogRead(PIN_CORRENTE);                         // a 1.ª leitura depois do arranque deita-se fora
    delay(2000);                                      // tempo para o sensor estabilizar (bateria desligada!)

    float soma = 0;
    for (int i = 0; i < 20; i++) soma += lerBruto();
    zeroVolts = (soma / 20) * VREF / 1023.0;

    Serial.print(F("Zero (sem corrente): "));
    Serial.print(zeroVolts, 3);
    Serial.print(F(" V   bateria: "));
    Serial.println(digitalRead(PIN_BATERIA) == HIGH ? F("LIGADA (o zero esta errado: desligue-a e faca reset)") : F("desligada (ok)"));
    Serial.println(F("ms,bateria,bruto,volts,dif_mV,corrente_A"));
}

void loop() {
    float bruto = lerBruto();
    float volts = bruto * VREF / 1023.0;
    float difMv = (volts - zeroVolts) * 1000.0;

    Serial.print(millis());                             Serial.print(',');
    Serial.print(digitalRead(PIN_BATERIA) == HIGH);     Serial.print(',');
    Serial.print(bruto, 1);                             Serial.print(',');
    Serial.print(volts, 3);                             Serial.print(',');
    Serial.print(difMv, 1);                             Serial.print(',');
    Serial.println(difMv / MV_POR_AMPERE, 2);
    delay(180);                                         // + 20 ms da média = ~5 linhas por segundo
}
