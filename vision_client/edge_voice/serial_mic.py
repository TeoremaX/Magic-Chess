"""One locally selected USB microphone; serialized access, no recording without explicit request."""
import threading,time
import serial
from serial.tools import list_ports
from record_nrf import capture
class SerialMic:
    def __init__(self):self.lock=threading.Lock();self.port=None
    def ports(self):return [{'device':x.device,'description':x.description} for x in list_ports.comports()]
    def connect(self,device):
        with self.lock:
            if device not in [p['device'] for p in self.ports()]:raise ValueError('Puerto no detectado')
            if self.port and self.port.is_open and self.port.port==device:return
            self._close()
            try:
                self.port=serial.Serial(device,115200,timeout=.25,write_timeout=2)
                time.sleep(2);self.port.reset_input_buffer()
            except Exception:
                self._close();raise
    def _close(self):
        if self.port:self.port.close()
        self.port=None
    def disconnect(self):
        with self.lock:self._close()
    def record(self):
        with self.lock:
            if not self.port or not self.port.is_open:raise ValueError('Conecta el microcontrolador primero')
            return capture(self.port)
    def device(self):
        with self.lock:return self.port.port if self.port and self.port.is_open else None
