#include <CoreAudio/CoreAudio.h>
#include <CoreFoundation/CoreFoundation.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static bool get_name(AudioDeviceID device, char *buffer, size_t length) {
    AudioObjectPropertyAddress address = {
        kAudioObjectPropertyName,
        kAudioObjectPropertyScopeGlobal,
        kAudioObjectPropertyElementMain,
    };
    CFStringRef name = NULL;
    UInt32 size = sizeof(name);
    OSStatus status = AudioObjectGetPropertyData(device, &address, 0, NULL, &size, &name);
    if (status != noErr || name == NULL) return false;
    bool ok = CFStringGetCString(name, buffer, (CFIndex)length, kCFStringEncodingUTF8);
    CFRelease(name);
    return ok;
}

static UInt32 input_channels(AudioDeviceID device) {
    AudioObjectPropertyAddress address = {
        kAudioDevicePropertyStreamConfiguration,
        kAudioDevicePropertyScopeInput,
        kAudioObjectPropertyElementMain,
    };
    UInt32 size = 0;
    if (AudioObjectGetPropertyDataSize(device, &address, 0, NULL, &size) != noErr || size == 0) return 0;
    AudioBufferList *list = malloc(size);
    if (!list) return 0;
    if (AudioObjectGetPropertyData(device, &address, 0, NULL, &size, list) != noErr) {
        free(list);
        return 0;
    }
    UInt32 channels = 0;
    for (UInt32 index = 0; index < list->mNumberBuffers; index++) {
        channels += list->mBuffers[index].mNumberChannels;
    }
    free(list);
    return channels;
}

static AudioDeviceID default_input(void) {
    AudioObjectPropertyAddress address = {
        kAudioHardwarePropertyDefaultInputDevice,
        kAudioObjectPropertyScopeGlobal,
        kAudioObjectPropertyElementMain,
    };
    AudioDeviceID device = kAudioObjectUnknown;
    UInt32 size = sizeof(device);
    AudioObjectGetPropertyData(kAudioObjectSystemObject, &address, 0, NULL, &size, &device);
    return device;
}

static AudioDeviceID *all_devices(UInt32 *count) {
    AudioObjectPropertyAddress address = {
        kAudioHardwarePropertyDevices,
        kAudioObjectPropertyScopeGlobal,
        kAudioObjectPropertyElementMain,
    };
    UInt32 size = 0;
    if (AudioObjectGetPropertyDataSize(kAudioObjectSystemObject, &address, 0, NULL, &size) != noErr) return NULL;
    AudioDeviceID *devices = malloc(size);
    if (!devices) return NULL;
    if (AudioObjectGetPropertyData(kAudioObjectSystemObject, &address, 0, NULL, &size, devices) != noErr) {
        free(devices);
        return NULL;
    }
    *count = size / sizeof(AudioDeviceID);
    return devices;
}

static void json_string(const char *value) {
    putchar('"');
    for (const unsigned char *cursor = (const unsigned char *)value; *cursor; cursor++) {
        switch (*cursor) {
            case '"': fputs("\\\"", stdout); break;
            case '\\': fputs("\\\\", stdout); break;
            case '\n': fputs("\\n", stdout); break;
            case '\r': fputs("\\r", stdout); break;
            case '\t': fputs("\\t", stdout); break;
            default:
                if (*cursor < 0x20) printf("\\u%04x", *cursor);
                else putchar(*cursor);
        }
    }
    putchar('"');
}

static int set_default(const char *wanted) {
    UInt32 count = 0;
    AudioDeviceID *devices = all_devices(&count);
    if (!devices) return 2;
    AudioDeviceID match = kAudioObjectUnknown;
    char name[1024];
    for (UInt32 index = 0; index < count; index++) {
        if (input_channels(devices[index]) == 0 || !get_name(devices[index], name, sizeof(name))) continue;
        if (strcmp(name, wanted) == 0) {
            match = devices[index];
            break;
        }
    }
    free(devices);
    if (match == kAudioObjectUnknown) {
        fputs("{\"ok\":false,\"error\":\"input device not found\"}\n", stdout);
        return 3;
    }
    AudioObjectPropertyAddress address = {
        kAudioHardwarePropertyDefaultInputDevice,
        kAudioObjectPropertyScopeGlobal,
        kAudioObjectPropertyElementMain,
    };
    UInt32 size = sizeof(match);
    OSStatus status = AudioObjectSetPropertyData(kAudioObjectSystemObject, &address, 0, NULL, size, &match);
    printf("{\"ok\":%s,\"status\":%d,\"device_id\":%u,\"name\":", status == noErr ? "true" : "false", (int)status, match);
    json_string(wanted);
    fputs("}\n", stdout);
    return status == noErr ? 0 : 4;
}

static int print_status(void) {
    UInt32 count = 0;
    AudioDeviceID *devices = all_devices(&count);
    if (!devices) return 2;
    AudioDeviceID current = default_input();
    char name[1024];
    fputs("{\"default_id\":", stdout);
    printf("%u,\"devices\":[", current);
    bool first = true;
    for (UInt32 index = 0; index < count; index++) {
        UInt32 channels = input_channels(devices[index]);
        if (channels == 0 || !get_name(devices[index], name, sizeof(name))) continue;
        if (!first) putchar(',');
        first = false;
        printf("{\"id\":%u,\"name\":", devices[index]);
        json_string(name);
        printf(",\"channels\":%u,\"default\":%s}", channels, devices[index] == current ? "true" : "false");
    }
    fputs("]}\n", stdout);
    free(devices);
    return 0;
}

int main(int argc, char **argv) {
    if (argc == 3 && strcmp(argv[1], "--set") == 0) return set_default(argv[2]);
    return print_status();
}
