# comm.py
import serial
import time
import config as config


class MeterComm:
    def __init__(self, port, baudrate, parity=None, timeout=3, retries=3):
        # parity 不传时，使用config里默认的PARITY
        if parity is None:
            parity = config.PARITY
        parity_dict = {'E': serial.PARITY_EVEN, 'O': serial.PARITY_ODD, 'N': serial.PARITY_NONE}
        ser_parity = parity_dict.get(parity, serial.PARITY_EVEN)

        self.ser = serial.Serial(
            port=port,
            baudrate=baudrate,
            bytesize=8,
            parity=ser_parity,
            stopbits=1,
            timeout=0.1
        )
        self.timeout = timeout
        self.retries = retries

    def send(self, frame: bytes):
        """只发送，不等待应答，给分片ACK用"""
        self.ser.reset_input_buffer()
        self.ser.write(frame)


    def recv(self) -> bytes:
        """单独接收一帧报文，找 68H 起始、16H结尾"""
        start_time = time.time()
        buf = bytearray()
        while (time.time() - start_time) < self.timeout:
            if self.ser.in_waiting:
                buf.extend(self.ser.read(self.ser.in_waiting))
                if len(buf) > 10 and buf[-1] == 0x16 and b'\x68' in buf:
                    return bytes(buf)
            time.sleep(0.01)
        return b""

    def send_recv(self, frame: bytes) -> bytes:
        """发送并接收，自带超时重传"""
        for attempt in range(self.retries):
            self.ser.reset_input_buffer()
            self.ser.write(frame)
            
            start_time = time.time()
            buf = bytearray()
            
            while (time.time() - start_time) < self.timeout:
                if self.ser.in_waiting:
                    buf.extend(self.ser.read(self.ser.in_waiting))
                    if len(buf) > 10 and buf[-1] == 0x16 and b'\x68' in buf:
                        return bytes(buf)
                time.sleep(0.01)
                
            print(f"⚠️ 第 {attempt+1} 次尝试未收到应答")
            
        return b""

    # ================= 新增的安全关闭机制 =================
    def close(self):
        """手动关闭串口，释放资源"""
        if hasattr(self, 'ser') and self.ser.is_open:
            self.ser.close()
            print("🔌 串口已安全关闭")

    def __enter__(self):
        """支持 with 语句：进入时直接返回对象自己"""
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        """支持 with 语句：无论是否发生异常，退出时自动关闭串口"""
        self.close()
