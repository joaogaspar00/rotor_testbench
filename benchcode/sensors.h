#pragma once

#include <Wire.h>
#include <Adafruit_BMP280.h>

#include "battery.h"

struct AirReading { float temperature; float pressure; float density; };  
struct ThrustReading { float gf; float newtons; };  
struct PowerReading { float current; float volts; float watts;};  

void initialSensorsSetup();

void initialAirSensorSetup();
void initialThrustSensorSetup();

bool thrustSensorOk();     // a célula está a responder? false se a tara falhou no arranque, ou se a célula deixou de responder (até ao reset)

void thrustSensorTare();

long thrustSensorOffset();  // o zero da célula (a última tara), em contagens da HX711

bool readAir(AirReading& air);

bool readThrust(ThrustReading& thrust);

bool readPower(PowerReading& power);
void currentSensorZeroing();      // o zero da corrente (~100 ms): só com o motor parado
float currentSensorZeroValue();   // o zero da corrente (o último medido), em contagens do analogRead() (~512)