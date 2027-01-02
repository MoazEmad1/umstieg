package io.github.moazemad1.umstieg.rider;

record Subscription(String endpoint, byte[] p256dh, byte[] auth) {
}
