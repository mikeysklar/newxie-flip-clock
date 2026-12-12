# Newxie Flip Clock

![Newxie flip clock](media/newxie_flip_clock.gif)

[Watch the MP4](media/newxie_flip_clock.mp4)

This is CircuitPython 11 running on the [Adafruit Newxie Nine](https://www.adafruit.com/product/6581). Each of the nine displays shows one digit cut out of moving color static, and the digits peel away from the bottom like a flip clock. The last display shows the month over the day.

## settings.toml

The clock sets its time over WiFi with NTP at startup. Add these lines to `settings.toml` on the CIRCUITPY drive:

```toml
CIRCUITPY_WIFI_SSID = "your_network"
CIRCUITPY_WIFI_PASSWORD = "your_password"
TZ_OFFSET = -5
```

`TZ_OFFSET` is your offset from UTC in hours (for example -8 for Pacific standard time). It defaults to -5 if left out. Without WiFi the clock starts at midnight.

## Brightness

Tap the touch pad under the first display to step the brightness through 100%, 50%, 20%, 5% and off. The date display is on only at 100%, because the ESP32-S3 has eight PWM channels for nine backlights.
