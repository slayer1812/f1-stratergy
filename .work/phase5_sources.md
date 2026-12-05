# Phase 5 external source

- Official OpenF1 documentation: https://openf1.org/docs/
- Location data: approximate car position at about 3.7 Hz, with x/y/z coordinates. It is useful for progress along the track but is not a surveyed boundary and lacks lateral placement detail.
- Car data: includes timestamped speed and DRS values.
- DRS mapping in the official documentation (FastF1 interpretation): 0/1 = off, 8 = detected/eligible once in activation zone, 10/12/14 = DRS on; 2/3/9 are unspecified.
- Phase 5 uses DRS values 10, 12, and 14 as active, and value 8 as eligible/detected.
