```
[filament_adc_sensor left_filament_sensor]
adc_pin: PA4
extruder: extruder
check_distance: 2.0        # take a measurement every 2 mm
check_times: 3             # 3 consecutive failures → runout (= minimum 6 mm)
adc_per_mm: 0.02           # Calibration: 0.2 ADC / 10 mm
threshold_ratio: 0.5       # ADC must change at least 50% of the expected value
pause_on_runout: True
runout_gcode:
    M117 Runout left filament
```

```
[filament_adc_sensor right_filament_sensor]
adc_pin: PA0
extruder: extruder1
check_distance: 2.0        # take a measurement every 2 mm
check_times: 3             # 3 consecutive failures → runout (= minimum 6 mm)
adc_per_mm: 0.02           # Calibration: 0.2 ADC / 10 mm
threshold_ratio: 0.5       # ADC must change at least 50% of the expected value
pause_on_runout: True
runout_gcode:
    M117 Runout right filament
```
