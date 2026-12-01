package org.libsdl.app;

import android.hardware.usb.*;
import android.os.Build;
import android.util.Log;
import java.util.Arrays;
import java.util.Locale;

class HIDDeviceUSB implements HIDDevice {

    private static final String TAG = "hidapi";

    protected HIDDeviceManager mManager;
    protected UsbDevice mDevice;
    protected int mInterfaceIndex;
    protected int mInterface;
    protected int mDeviceId;
    protected UsbDeviceConnection mConnection;
    protected UsbEndpoint mInputEndpoint;
    protected UsbEndpoint mOutputEndpoint;
    protected volatile InputThread mInputThread;
    // (Hunt v1.4.6 ronda 30, A4-R30-01.) Volatile: close() (UI thread)
    // signals the input thread through these, and the run loop reads
    // them every iteration -- including the identity check below, which
    // must see a close() that nulled mInputThread even when the thread
    // is not inside a JNI call at that moment. Before this the signal
    // was only visible because the loop always crossed the JNI
    // bulkTransfer call; that was an implicit barrier, not a guarantee.
    // (Coordinador R30.) mInputThread es volatile tambien: el chequeo
    // de identidad del run loop lo lee entre hilos tras un re-open, y
    // open() escribe mRunning antes que mInputThread, asi que el
    // volatile de mRunning solo no ordena esa lectura.
    protected volatile boolean mRunning;
    protected volatile boolean mFrozen;

    public HIDDeviceUSB(HIDDeviceManager manager, UsbDevice usbDevice, int interface_index) {
        mManager = manager;
        mDevice = usbDevice;
        mInterfaceIndex = interface_index;
        mInterface = mDevice.getInterface(mInterfaceIndex).getId();
        mDeviceId = manager.getDeviceIDForIdentifier(getIdentifier());
        mRunning = false;
    }

    String getIdentifier() {
        return String.format(Locale.ENGLISH, "%s/%x/%x/%d", mDevice.getDeviceName(), mDevice.getVendorId(), mDevice.getProductId(), mInterfaceIndex);
    }

    @Override
    public int getId() {
        return mDeviceId;
    }

    @Override
    public int getVendorId() {
        return mDevice.getVendorId();
    }

    @Override
    public int getProductId() {
        return mDevice.getProductId();
    }

    @Override
    public String getSerialNumber() {
        String result = null;
        try {
            result = mDevice.getSerialNumber();
        }
        catch (SecurityException exception) {
            //Log.w(TAG, "App permissions mean we cannot get serial number for device " + getDeviceName() + " message: " + exception.getMessage());
        }
        if (result == null) {
            result = "";
        }
        return result;
    }

    @Override
    public int getVersion() {
        return 0;
    }

    @Override
    public String getManufacturerName() {
        String result;
        result = mDevice.getManufacturerName();
        if (result == null) {
            result = String.format("%x", getVendorId());
        }
        return result;
    }

    @Override
    public String getProductName() {
        String result;
        result = mDevice.getProductName();
        if (result == null) {
            result = String.format("%x", getProductId());
        }
        return result;
    }

    @Override
    public UsbDevice getDevice() {
        return mDevice;
    }

    String getDeviceName() {
        return getManufacturerName() + " " + getProductName() + "(0x" + String.format("%x", getVendorId()) + "/0x" + String.format("%x", getProductId()) + ")";
    }

    @Override
    public boolean open() {
        mConnection = mManager.getUSBManager().openDevice(mDevice);
        if (mConnection == null) {
            Log.w(TAG, "Unable to open USB device " + getDeviceName());
            return false;
        }

        // Force claim our interface
        UsbInterface iface = mDevice.getInterface(mInterfaceIndex);
        if (!mConnection.claimInterface(iface, true)) {
            Log.w(TAG, "Failed to claim interfaces on USB device " + getDeviceName());
            close();
            return false;
        }

        // Find the endpoints
        for (int j = 0; j < iface.getEndpointCount(); j++) {
            UsbEndpoint endpt = iface.getEndpoint(j);
            switch (endpt.getDirection()) {
            case UsbConstants.USB_DIR_IN:
                if (mInputEndpoint == null) {
                    mInputEndpoint = endpt;
                }
                break;
            case UsbConstants.USB_DIR_OUT:
                if (mOutputEndpoint == null) {
                    mOutputEndpoint = endpt;
                }
                break;
            }
        }

        // Make sure the required endpoints were present
        if (mInputEndpoint == null || mOutputEndpoint == null) {
            Log.w(TAG, "Missing required endpoint on USB device " + getDeviceName());
            close();
            return false;
        }

        // Start listening for input
        mRunning = true;
        mInputThread = new InputThread();
        mInputThread.start();

        return true;
    }

    @Override
    public int writeReport(byte[] report, boolean feature) {
        // (Hunt v1.4.6 ronda 20, A4-R20-04.) USB twin of A4-R19-06 (BLE):
        // a null or empty report NPE'd / AIOOBE'd on report.length /
        // report[0] below. Fail at the source with a precise log instead
        // of the manager's generic catch.
        if (report == null || report.length == 0) {
            Log.w(TAG, "writeReport() called with null or empty report");
            return -1;
        }
        if (mConnection == null) {
            Log.w(TAG, "writeReport() called with no device connection");
            return -1;
        }

        if (feature) {
            int res = -1;
            int offset = 0;
            int length = report.length;
            boolean skipped_report_id = false;
            // (Hunt v1.4.6 ronda 32, A4-R32-01.) report[0] is a SIGNED
            // Java byte: a feature report id >= 0x80 sign-extends to a
            // negative int, and (3 << 8) | report_number then yields a
            // negative wValue (0xFFFFFF80 for id 0x80) instead of
            // 0x0380 -- the 16-bit wValue the USB stack delivers is
            // 0xFF80 (report TYPE 0xFF, invalid) instead of 0x0380
            // (type 3 = feature, id 0x80), so the controlTransfer
            // fails. Same family as the BLE twin A4-R31-01 (report[0]
            // & 0xFF there): the readReport() site below has the same
            // bug, and the PS3 driver reads feature reports 0xF2/0xF5
            // on USB at init (SDL_hidapi_ps3.c:192/201) -- with this
            // bug InitDevice fails and a USB PS3 pad never registers.
            // Mask to unsigned, as StfsAsset/StfsExtractor already do
            // for their byte reads. The == 0x0 check below is unchanged.
            int report_number = report[0] & 0xFF;

            if (report_number == 0x0) {
                ++offset;
                --length;
                skipped_report_id = true;
            }

            res = mConnection.controlTransfer(
                UsbConstants.USB_TYPE_CLASS | 0x01 /*RECIPIENT_INTERFACE*/ | UsbConstants.USB_DIR_OUT,
                0x09/*HID set_report*/,
                (3/*HID feature*/ << 8) | report_number,
                mInterface,
                report, offset, length,
                1000/*timeout millis*/);

            if (res < 0) {
                Log.w(TAG, "writeFeatureReport() returned " + res + " on device " + getDeviceName());
                return -1;
            }

            if (skipped_report_id) {
                ++length;
            }
            return length;
        } else {
            int res = mConnection.bulkTransfer(mOutputEndpoint, report, report.length, 1000);
            if (res != report.length) {
                Log.w(TAG, "writeOutputReport() returned " + res + " on device " + getDeviceName());
            }
            return res;
        }
    }

    @Override
    public boolean readReport(byte[] report, boolean feature) {
        // (Hunt v1.4.6 ronda 20, A4-R20-04.) USB twin of A4-R19-06 (BLE):
        // a null or empty report NPE'd / AIOOBE'd on report.length /
        // report[0] below -- before the mConnection check. Fail at the
        // source with a precise log instead of the manager's generic catch.
        if (report == null || report.length == 0) {
            Log.w(TAG, "readReport() called with null or empty report");
            return false;
        }
        int res = -1;
        int offset = 0;
        int length = report.length;
        boolean skipped_report_id = false;
        // (Hunt v1.4.6 ronda 32, A4-R32-01.) Same signed-byte wValue bug
        // as writeReport() above: (type << 8) | report_number with a
        // negative report_number builds an invalid report type
        // (0xFFF2 for the PS3 feature report 0xF2 instead of 0x01F2),
        // so the get_report controlTransfer fails and the PS3 init
        // reads (0xF2/0xF5) fail. Mask to unsigned.
        int report_number = report[0] & 0xFF;

        if (mConnection == null) {
            Log.w(TAG, "readReport() called with no device connection");
            return false;
        }

        if (report_number == 0x0) {
            /* Offset the return buffer by 1, so that the report ID
               will remain in byte 0. */
            ++offset;
            --length;
            skipped_report_id = true;
        }

        res = mConnection.controlTransfer(
            UsbConstants.USB_TYPE_CLASS | 0x01 /*RECIPIENT_INTERFACE*/ | UsbConstants.USB_DIR_IN,
            0x01/*HID get_report*/,
            ((feature ? 3/*HID feature*/ : 1/*HID Input*/) << 8) | report_number,
            mInterface,
            report, offset, length,
            1000/*timeout millis*/);

        if (res < 0) {
            Log.w(TAG, "getFeatureReport() returned " + res + " on device " + getDeviceName());
            return false;
        }

        if (skipped_report_id) {
            ++res;
            ++length;
        }

        byte[] data;
        if (res == length) {
            data = report;
        } else {
            data = Arrays.copyOfRange(report, 0, res);
        }
        mManager.HIDDeviceReportResponse(mDeviceId, data);

        return true;
    }

    @Override
    public void close() {
        // (Hunt v1.4.6 ronda 30, A4-R30-01.) Bounded join: the old code
        // joined the input thread with no timeout, on the UI thread
        // (handleUsbDeviceDetached, and HIDDeviceManager.close() under
        // the manager lock from SDLActivity.onDestroy), so a
        // bulkTransfer that never returns hung the UI forever -- the
        // only bound was the 1000 ms transfer timeout below, which is
        // a property of the USB stack, not a guarantee in this code.
        // 3000 ms is 3x that timeout (a transfer that started just
        // before close() returns within ~1 s, plus margin for one
        // queued report and scheduling jitter on a loaded phone), and
        // stays under the 5 s input-dispatch ANR threshold. On timeout
        // the thread is left behind as a zombie: it exits on its own
        // when the transfer finally returns (mRunning is false, and
        // the run loop also checks it is still the current input
        // thread, so a later open() can never resurrect it), and the
        // connection is released anyway -- the in-flight transfer
        // then fails and the thread's catch breaks the loop. Only
        // clear mInputThread if it is still the thread we waited for,
        // so a concurrent re-open is never unlinked. An
        // InterruptedException on the caller used to be swallowed (the
        // catch cleared the interrupt status and the loop retried the
        // join, so the caller could never be interrupted out of the
        // wait); now the flag is restored and the wait ends.
        mRunning = false;
        InputThread thread = mInputThread;
        if (thread != null) {
            thread.interrupt();
            try {
                thread.join(3000);
            } catch (InterruptedException e) {
                Thread.currentThread().interrupt();
            }
            if (thread.isAlive()) {
                Log.w(TAG, "Input thread for " + getDeviceName() + " did not stop within 3000 ms; leaving it to exit on its own");
            }
            if (mInputThread == thread) {
                mInputThread = null;
            }
        }
        if (mConnection != null) {
            UsbInterface iface = mDevice.getInterface(mInterfaceIndex);
            mConnection.releaseInterface(iface);
            mConnection.close();
            mConnection = null;
        }
    }

    @Override
    public void shutdown() {
        close();
        mManager = null;
    }

    @Override
    public void setFrozen(boolean frozen) {
        mFrozen = frozen;
    }

    protected class InputThread extends Thread {
        @Override
        public void run() {
            int packetSize = mInputEndpoint.getMaxPacketSize();
            byte[] packet = new byte[packetSize];
            // (Hunt v1.4.6 ronda 30, A4-R30-01.) Also stop if this
            // thread is no longer the device's input thread: close()
            // with a join timeout can leave a zombie behind, and a
            // later open() sets mRunning true again -- without the
            // identity check the zombie would resume delivering
            // reports alongside the new thread.
            while (mRunning && mInputThread == this) {
                int r;
                try
                {
                    r = mConnection.bulkTransfer(mInputEndpoint, packet, packetSize, 1000);
                }
                catch (Exception e)
                {
                    Log.v(TAG, "Exception in UsbDeviceConnection bulktransfer: " + e);
                    break;
                }
                if (r < 0) {
                    // Could be a timeout or an I/O error
                }
                if (r > 0) {
                    byte[] data;
                    if (r == packetSize) {
                        data = packet;
                    } else {
                        data = Arrays.copyOfRange(packet, 0, r);
                    }

                    // (Hunt v1.4.6 ronda 30, A4-R30-01.) Do not deliver
                    // a report that arrived after close(): the loop
                    // condition above is only re-checked after this
                    // delivery, so without this a zombie thread whose
                    // transfer returns with data post-close would
                    // deliver one stale report. In normal operation
                    // both are true here, so this changes nothing else.
                    if (!mFrozen && mRunning && mInputThread == this) {
                        mManager.HIDDeviceInputReport(mDeviceId, data);
                    }
                }
            }
        }
    }
}
