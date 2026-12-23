# RC low-pass filter

A resistor and a capacitor let slow signals through and hold back fast ones. The output is taken across the capacitor, and the turning point is the **cutoff frequency**:

$$
f_c = \frac{1}{2\pi RC}
$$

> [!TIP]
> At $f_c$ the output is about 70.7% of the input, which is −3 dB.

## Choosing parts

```mermaid
flowchart LR
  A[Pick a cutoff] --> B[Pick C] --> C[Work out R] --> D{Standard value?}
  D -- Yes --> E[Build it]
  D -- No --> B
```

| Cutoff | C | R | Used for |
|---:|---|---|---|
| 160 Hz | 1 µF | 1 kΩ | Smoothing a sensor |
| 1.6 kHz | 100 nF | 1 kΩ | Audio treble cut |
| 16 kHz | 10 nF | 1 kΩ | Noise before an ADC |

## In code

```python
from math import pi

def cutoff(r, c):
    """Cutoff frequency in hertz."""
    return 1 / (2 * pi * r * c)

print(f"{cutoff(1_000, 1e-6):.0f} Hz")  # 159 Hz
```

- [x] Work out the values
- [ ] Measure it on the bench
