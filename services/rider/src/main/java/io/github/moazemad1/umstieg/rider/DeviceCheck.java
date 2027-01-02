package io.github.moazemad1.umstieg.rider;

import org.springframework.http.HttpHeaders;
import org.springframework.http.HttpStatus;
import org.springframework.web.servlet.HandlerInterceptor;

import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;

class DeviceCheck implements HandlerInterceptor {

    static final String DEVICE = "device";
    private static final String BEARER = "Bearer ";

    private final Devices devices;

    DeviceCheck(Devices devices) {
        this.devices = devices;
    }

    @Override
    public boolean preHandle(HttpServletRequest request, HttpServletResponse response, Object handler) {
        String header = request.getHeader(HttpHeaders.AUTHORIZATION);
        byte[] id = Devices.idOf(header != null && header.startsWith(BEARER) ? header.substring(BEARER.length()) : null)
                .orElseThrow(() -> new Refused(HttpStatus.UNAUTHORIZED, "no device"));
        boolean registering = request.getMethod().equals("PUT") && request.getRequestURI().equals("/api/device");
        if (!registering && !devices.exists(id)) {
            throw new Refused(HttpStatus.UNAUTHORIZED, "unknown device");
        }
        request.setAttribute(DEVICE, id);
        return true;
    }
}
