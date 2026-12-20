/**
 ******************************************************************************
 * Xenia : Xbox 360 Emulator Research Project                                 *
 ******************************************************************************
 * Copyright 2022 Ben Vanik. All rights reserved.                             *
 * Released under the BSD license - see LICENSE in the root for more details. *
 ******************************************************************************
 *
 * @modified    Tom Clay, 2026 - Adapted for ReXGlue runtime
 */

#include <cstring>

#include <rex/cvar.h>
#include <rex/kernel/xam/private.h>
#include <rex/logging.h>
#include <rex/hook.h>
#include <rex/types.h>
#include <rex/system/flags.h>
#include <rex/system/kernel_state.h>
#include <rex/system/xenumerator.h>
#include <rex/system/xthread.h>
#include <rex/system/xtypes.h>

REXCVAR_DEFINE_UINT32(user_country, 103, "Kernel", "User's country ID");

// TODO(gibbed): put these forward decls in a header somewhere.

namespace rex {
namespace kernel {
namespace xam {
uint32_t xeXGetGameRegion();
}  // namespace xam
}  // namespace kernel
}  // namespace rex

namespace rex {
namespace kernel {
namespace xam {

// (Hunt v1.4.6, ronda 8, A3-R8-06.) This file had no range helper:
// every entry below only NULL-checked its guest pointers, and
// TranslateVirtual never validates or returns null, so a wild
// pointer SIGSEGVd the host. Same heap validation as A3-R4-07
// (xam_app.cpp): reject a range that wraps past 4 GiB, starts or
// ends outside any heap, or spans heaps of different kinds (or
// two physical heaps); inside a single heap require the pages to
// be accessible; across a heap boundary validate both ends
// (A3-R8-13).
static bool GuestRangeAccessible(uint32_t guest_address, size_t length, bool writable) {
  if (!length) {
    return true;
  }
  if (length > UINT32_MAX - guest_address) {
    return false;
  }
  uint32_t high_address = guest_address + static_cast<uint32_t>(length) - 1;
  rex::memory::BaseHeap* start_heap = REX_KERNEL_MEMORY()->LookupHeap(guest_address);
  rex::memory::BaseHeap* end_heap = REX_KERNEL_MEMORY()->LookupHeap(high_address);
  if (!start_heap || !end_heap) {
    return false;
  }
  bool start_physical =
      start_heap->heap_type() == rex::memory::HeapType::kGuestPhysical;
  bool end_physical =
      end_heap->heap_type() == rex::memory::HeapType::kGuestPhysical;
  if (start_physical != end_physical || (start_physical && start_heap != end_heap)) {
    return false;
  }
  if (start_heap == end_heap) {
    auto access = start_heap->QueryRangeAccess(guest_address, high_address);
    if (start_physical) {
      return access == rex::memory::PageAccess::kReadWrite;
    }
    return writable ? access == rex::memory::PageAccess::kReadWrite
                    : access != rex::memory::PageAccess::kNoAccess;
  }
  // (Hunt v1.4.6, ronda 8, A3-R8-13.) The range straddles a heap
  // boundary -- legitimate allocations never do (each allocation
  // lives in a single heap) -- and the old code returned true here
  // without checking anything, so a buffer whose first page is
  // uncommitted or NoAccess sailed through every GuestRange* check.
  // Validate both ends instead: the tail of the start heap and the
  // head of the end heap, with the same read/write rule as above.
  // (Hunt v1.4.6, ronda 9, A3-R9-10.) A range spanning more than
  // two heaps is rejected outright below: the middle heap would
  // otherwise go unchecked, and no legitimate range spans even
  // one boundary (see the R8-13 comment above).
  auto range_ok = [&](rex::memory::PageAccess access) {
    if (start_physical) {
      return access == rex::memory::PageAccess::kReadWrite;
    }
    return writable ? access == rex::memory::PageAccess::kReadWrite
                    : access != rex::memory::PageAccess::kNoAccess;
  };
  uint32_t start_heap_end = start_heap->heap_base() + start_heap->heap_size() - 1;
  // (Hunt v1.4.6, ronda 9, A3-R9-10.) The heap right after the start
  // heap must be the end heap: anything else means the range spans
  // three or more heaps (or a gap in the heap map) and the middle heap
  // would go unchecked. Reject outright instead of validating only
  // the two ends.
  if (REX_KERNEL_MEMORY()->LookupHeap(start_heap_end + 1) != end_heap) {
    return false;
  }
  return range_ok(start_heap->QueryRangeAccess(guest_address, start_heap_end)) &&
         range_ok(end_heap->QueryRangeAccess(end_heap->heap_base(), high_address));
}

static bool GuestRangeReadable(uint32_t guest_address, size_t length) {
  return GuestRangeAccessible(guest_address, length, false);
}

static bool GuestRangeWritable(uint32_t guest_address, size_t length) {
  return GuestRangeAccessible(guest_address, length, true);
}

// Table lookups.

uint8_t xeXamGetOnlineCountryFromLocale(uint8_t id) {
  static uint8_t const table[] = {
      2,  6,  5,  8,  13, 16, 19, 20, 21,  23, 25, 32, 34,  24, 37,  39, 42,  46, 44, 50, 53, 56,
      71, 74, 76, 75, 82, 84, 91, 93, 109, 31, 90, 18, 101, 35, 103, 88, 236, 99, 4,  89, 45, 1,
  };
#pragma warning(suppress : 6385)
  return id < rex::countof(table) ? table[id] : 0;
}

const char16_t* xeXamGetOnlineCountryString(uint8_t id) {
  static const char16_t* const table[] = {
      u"ZZ",   u"AE", u"AL",   u"AM", u"AR", u"AT", u"AU",   u"AZ", u"BE",   u"BG", u"BH",
      u"BN",   u"BO", u"BR",   u"BY", u"BZ", u"CA", nullptr, u"CH", u"CL",   u"CN", u"CO",
      u"CR",   u"CZ", u"DE",   u"DK", u"DO", u"DZ", u"EC",   u"EE", u"EG",   u"ES", u"FI",
      u"FO",   u"FR", u"GB",   u"GE", u"GR", u"GT", u"HK",   u"HN", u"HR",   u"HU", u"ID",
      u"IE",   u"IL", u"IN",   u"IQ", u"IR", u"IS", u"IT",   u"JM", u"JO",   u"JP", u"KE",
      u"KG",   u"KR", u"KW",   u"KZ", u"LB", u"LI", u"LT",   u"LU", u"LV",   u"LY", u"MA",
      u"MC",   u"MK", u"MN",   u"MO", u"MV", u"MX", u"MY",   u"NI", u"NL",   u"NO", u"NZ",
      u"OM",   u"PA", u"PE",   u"PH", u"PK", u"PL", u"PR",   u"PT", u"PY",   u"QA", u"RO",
      u"RU",   u"SA", u"SE",   u"SG", u"SI", u"SK", nullptr, u"SV", u"SY",   u"TH", u"TN",
      u"TR",   u"TT", u"TW",   u"UA", u"US", u"UY", u"UZ",   u"VE", u"VN",   u"YE", u"ZA",
      u"ZW",   u"AF", nullptr, u"AD", u"AO", u"AI", nullptr, u"AG", u"AW",   u"BS", u"BD",
      u"BB",   u"BJ", u"BM",   u"BT", u"BA", u"BW", u"BF",   u"BI", u"KH",   u"CM", u"CV",
      u"KY",   u"CF", u"TD",   u"CX", u"CC", u"KM", u"CG",   u"CD", u"CK",   u"CI", u"CY",
      u"DJ",   u"DM", nullptr, u"GQ", u"ER", u"ET", u"FK",   u"FJ", u"GF",   u"PF", u"GA",
      u"GM",   u"GH", u"GI",   u"GL", u"GD", u"GP", nullptr, u"GG", u"GN",   u"GW", u"GY",
      u"HT",   u"JE", u"KI",   u"LA", u"LS", u"LR", u"MG",   u"MW", u"ML",   u"MT", u"MH",
      u"MQ",   u"MR", u"MU",   u"YT", u"FM", u"MD", u"ME",   u"MS", u"MZ",   u"MM", u"NA",
      u"NR",   u"NP", u"AN",   u"NC", u"NE", u"NG", u"NU",   u"NF", nullptr, u"PW", u"PS",
      u"PG",   u"PN", u"RE",   u"RW", u"WS", u"SM", u"ST",   u"SN", u"RS",   u"SC", u"SL",
      u"SB",   u"SO", u"LK",   u"SH", u"KN", u"LC", u"PM",   u"VC", u"SR",   u"SZ", u"TJ",
      u"TZ",   u"TL", u"TG",   u"TK", u"TO", u"TM", u"TC",   u"TV", u"UG",   u"VU", u"VA",
      nullptr, u"VG", u"WF",   u"EH", u"ZM", u"ZZ",
  };
#pragma warning(suppress : 6385)
  return id < rex::countof(table) ? table[id] : nullptr;
}

const char16_t* xeXamGetCountryString(uint8_t id) {
  static const char16_t* const table[] = {
      u"ZZ", u"AE", u"AL", u"AM",   u"AR",   u"AT", u"AU", u"AZ", u"BE", u"BG", u"BH", u"BN", u"BO",
      u"BR", u"BY", u"BZ", u"CA",   nullptr, u"CH", u"CL", u"CN", u"CO", u"CR", u"CZ", u"DE", u"DK",
      u"DO", u"DZ", u"EC", u"EE",   u"EG",   u"ES", u"FI", u"FO", u"FR", u"GB", u"GE", u"GR", u"GT",
      u"HK", u"HN", u"HR", u"HU",   u"ID",   u"IE", u"IL", u"IN", u"IQ", u"IR", u"IS", u"IT", u"JM",
      u"JO", u"JP", u"KE", u"KG",   u"KR",   u"KW", u"KZ", u"LB", u"LI", u"LT", u"LU", u"LV", u"LY",
      u"MA", u"MC", u"MK", u"MN",   u"MO",   u"MV", u"MX", u"MY", u"NI", u"NL", u"NO", u"NZ", u"OM",
      u"PA", u"PE", u"PH", u"PK",   u"PL",   u"PR", u"PT", u"PY", u"QA", u"RO", u"RU", u"SA", u"SE",
      u"SG", u"SI", u"SK", nullptr, u"SV",   u"SY", u"TH", u"TN", u"TR", u"TT", u"TW", u"UA", u"US",
      u"UY", u"UZ", u"VE", u"VN",   u"YE",   u"ZA", u"ZW", u"ZZ",
  };
#pragma warning(suppress : 6385)
  return id < rex::countof(table) ? table[id] : nullptr;
}

const char16_t* xeXamGetLanguageString(uint8_t id) {
  static const char16_t* const table[] = {
      u"zz", u"en",   u"ja", u"de", u"fr", u"es", u"it", u"ko", u"zh",
      u"pt", nullptr, u"pl", u"ru", u"sv", u"tr", u"nb", u"nl", u"zh",
  };
#pragma warning(suppress : 6385)
  return id < rex::countof(table) ? table[id] : nullptr;
}

const char16_t* xeXamGetLocaleString(uint8_t id) {
  static const char16_t* const table[] = {
      u"ZZ", u"AU", u"AT", u"BE", u"BR", u"CA", u"CL", u"CN", u"CO", u"CZ", u"DK",
      u"FI", u"FR", u"DE", u"GR", u"HK", u"HU", u"IN", u"IE", u"IT", u"JP", u"KR",
      u"MX", u"NL", u"NZ", u"NO", u"PL", u"PT", u"SG", u"SK", u"ZA", u"ES", u"SE",
      u"CH", u"TW", u"GB", u"US", u"RU", u"ZZ", u"TR", u"AR", u"SA", u"IL", u"AE",
  };
#pragma warning(suppress : 6385)
  return id < rex::countof(table) ? table[id] : nullptr;
}

uint8_t xeXamGetLocaleFromOnlineCountry(uint8_t id) {
  static uint8_t const table[] = {
      0,  43, 0,  0,  40, 2,  1, 0,  3,  0, 0,  0,  0,  4,  0, 0,  5,  0,  33, 6,  7,  8,  0,  9,
      13, 10, 0,  0,  0,  0,  0, 31, 11, 0, 12, 35, 0,  14, 0, 15, 0,  0,  16, 0,  18, 42, 17, 0,
      0,  0,  19, 0,  0,  20, 0, 0,  21, 0, 0,  0,  0,  0,  0, 0,  0,  0,  0,  0,  0,  0,  0,  22,
      0,  0,  23, 25, 24, 0,  0, 0,  0,  0, 26, 0,  27, 0,  0, 0,  37, 41, 32, 28, 0,  29, 0,  0,
      0,  0,  0,  39, 0,  34, 0, 36, 0,  0, 0,  0,  0,  30, 0, 0,  0,  0,  0,  0,  0,  0,  0,  0,
      0,  0,  0,  0,  0,  0,  0, 0,  0,  0, 0,  0,  0,  0,  0, 0,  0,  0,  0,  0,  0,  0,  0,  0,
      0,  0,  0,  0,  0,  0,  0, 0,  0,  0, 0,  0,  0,  0,  0, 0,  0,  0,  0,  0,  0,  0,  0,  0,
      0,  0,  0,  0,  0,  0,  0, 0,  0,  0, 0,  0,  0,  0,  0, 0,  0,  0,  0,  0,  0,  0,  0,  0,
      0,  0,  0,  0,  0,  0,  0, 0,  0,  0, 0,  0,  0,  0,  0, 0,  0,  0,  0,  0,  0,  0,  0,  0,
      0,  0,  0,  0,  0,  0,  0, 0,  0,  0, 0,  0,  0,  0,  0, 0,  0,  0,  0,  0,  38,
  };
#pragma warning(suppress : 6385)
  return id < rex::countof(table) ? table[id] : 0;
}

uint8_t xeXamGetLanguageFromOnlineLanguage(uint8_t id) {
  static uint8_t const table[] = {
      0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 17, 11, 12, 1, 1, 15, 16, 13, 1, 1, 1,
      1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1,  1,  1,  1, 1, 14, 1,  1,  1, 1, 1,
      1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1,  1,  1,  1, 1, 1,  1,  1,  1,
  };
#pragma warning(suppress : 6385)
  return id < rex::countof(table) ? table[id] : 0;
}

const char16_t* xeXamGetOnlineLanguageString(uint8_t id) {
  static const char16_t* const table[] = {
      u"zz", u"en", u"ja", u"de", u"fr", u"es", u"it", u"ko", u"zh", u"pt", u"zh", u"pl", u"ru",
      u"da", u"fi", u"nb", u"nl", u"sv", u"cs", u"el", u"hu", u"sk", u"id", u"ms", u"ar", u"bg",
      u"et", u"hr", u"he", u"is", u"kk", u"lt", u"lv", u"ro", u"sl", u"th", u"tr", u"uk", u"vi",
      u"ps", u"sq", u"hy", u"bn", u"be", u"km", u"am", u"fo", u"ka", u"kl", u"sw", u"ky", u"lb",
      u"mk", u"mt", u"mn", u"ne", u"ur", u"rw", u"wo", u"si", u"tk",
  };
#pragma warning(suppress : 6385)
  return id < rex::countof(table) ? table[id] : nullptr;
}

uint8_t xeXamGetCountryFromOnlineCountry(uint8_t id) {
  static uint8_t const table[] = {
      0,   1,   2,   3,   4,   5,   6,   7,   8,   9,   10,  11, 12, 13, 14, 15, 16,  0,  18, 19,
      20,  21,  22,  23,  24,  25,  26,  27,  28,  29,  30,  31, 32, 33, 34, 35, 36,  37, 38, 39,
      40,  41,  42,  43,  44,  45,  46,  47,  48,  49,  50,  51, 52, 53, 54, 55, 56,  57, 58, 59,
      60,  61,  62,  63,  64,  65,  66,  67,  68,  69,  70,  71, 72, 73, 74, 75, 76,  77, 78, 79,
      80,  81,  82,  83,  84,  85,  86,  87,  88,  89,  90,  91, 92, 93, 0,  95, 96,  97, 98, 99,
      100, 101, 102, 103, 104, 105, 106, 107, 108, 109, 110, 0,  0,  0,  0,  0,  0,   0,  0,  0,
      0,   0,   0,   0,   0,   0,   0,   0,   0,   0,   0,   0,  0,  0,  0,  0,  0,   0,  0,  0,
      0,   0,   0,   0,   0,   0,   0,   0,   0,   0,   0,   0,  0,  0,  0,  0,  0,   0,  0,  0,
      0,   0,   0,   0,   0,   0,   0,   0,   0,   0,   0,   0,  0,  0,  0,  0,  0,   0,  0,  0,
      0,   0,   0,   0,   0,   0,   0,   0,   0,   0,   0,   0,  0,  0,  0,  0,  0,   0,  0,  0,
      0,   0,   0,   0,   0,   0,   0,   0,   0,   0,   0,   0,  0,  0,  0,  0,  0,   0,  0,  0,
      0,   0,   0,   0,   0,   0,   0,   0,   0,   0,   0,   0,  0,  0,  0,  0,  111,
  };
#pragma warning(suppress : 6385)
  return id < rex::countof(table) ? table[id] : 0;
}

uint8_t xeXamGetLocaleFromCountry(uint8_t id) {
  static uint8_t const table[] = {
      0,  43, 0,  0, 40, 2,  1,  0,  3,  0,  0,  0,  0,  4,  0,  0,  5,  0,  33, 6,  7,  8,  0,
      9,  13, 10, 0, 0,  0,  0,  0,  31, 11, 0,  12, 35, 0,  14, 0,  15, 0,  0,  16, 0,  18, 42,
      17, 0,  0,  0, 19, 0,  0,  20, 0,  0,  21, 0,  0,  0,  0,  0,  0,  0,  0,  0,  0,  0,  0,
      0,  0,  22, 0, 0,  23, 25, 24, 0,  0,  0,  0,  0,  26, 0,  27, 0,  0,  0,  37, 41, 32, 28,
      0,  29, 0,  0, 0,  0,  0,  39, 0,  34, 0,  36, 0,  0,  0,  0,  0,  30, 0,  38,
  };
#pragma warning(suppress : 6385)
  return id < rex::countof(table) ? table[id] : 0;
}

// Helpers.

uint8_t xeXamGetLocaleEx(uint8_t max_country_id, uint8_t max_locale_id) {
  // TODO(gibbed): rework when XConfig is cleanly implemented.
  // R9: validate before truncating (359 used to become 103/US) and
  // treat locale 0 (unmapped country) as not found, not as "ZZ".
  uint32_t country_raw = REXCVAR_GET(user_country);
  // R15: invalid country falls through to language fallback below,
  // same as an unmapped country (es + country 999 must not become US).
  uint8_t country_id = (country_raw >= 1 && country_raw <= 111)
      ? static_cast<uint8_t>(country_raw) : 0;
  /*if (XSUCCEEDED(xboxkrnl::xeExGetXConfigSetting(
          3, 14, &country_id, sizeof(country_id), nullptr))) {*/
  if (country_id <= max_country_id) {
    uint8_t locale_id = xeXamGetLocaleFromCountry(country_id);
    if (locale_id != 0 && locale_id <= max_locale_id) {
      return locale_id;
    }
  }
  /*}*/

  // R14: unmapped country (locale 0, e.g. es-PE) falls back by the
  // selected language before region, so Spanish does not become US.
  {
    uint32_t lang = REXCVAR_GET(user_language);
    uint8_t by_lang = 0;
    switch (lang) {
      // R15: ids verified against xeXamGetLocaleString table above
      // (R14 crossed it/de/fr/ko and omitted pt/ru).
      case 5: by_lang = 31; break;   // es -> ES
      case 6: by_lang = 19; break;   // it -> IT
      case 3: by_lang = 13; break;   // de -> DE
      case 4: by_lang = 12; break;   // fr -> FR
      case 7: by_lang = 21; break;   // ko -> KR
      case 2: by_lang = 20; break;   // ja -> JP
      case 9: by_lang = 4; break;    // pt -> BR (bundle is brazilian)
      case 12: by_lang = 37; break;  // ru -> RU
      case 11: by_lang = 26; break;  // pl -> PL
      case 1: by_lang = 36; break;   // en -> US
      default: break;
    }
    if (by_lang != 0 && by_lang <= max_locale_id) return by_lang;
  }
  // couldn't find locale, fallback from game region.
  auto game_region = xeXGetGameRegion();
  auto region = static_cast<uint8_t>((game_region & 0xFF00u) >> 8);
  if (region == 1) {
    return game_region == 0x101 ? 20 /* JP */ : 21 /* KR */;
  }
  return region == 2 ? 35 /* GB */ : 36 /* US */;
}

uint8_t xeXamGetLocale() {
  return xeXamGetLocaleEx(111, 43);
}

// Exports.

u32 XamGetLocale_entry() {
  return static_cast<uint8_t>(xeXamGetLocale());
}

// R9: XamGetLanguage/XamGetCountry return the id directly (like
// XamGetLocale), not an HRESULT; the stub returned 0x80070490 as a
// "language id". Follow the user's selector cvars, validated.
u32 XamGetLanguage_entry() {
  uint32_t lang = REXCVAR_GET(user_language);
  if (lang >= 1 && lang <= 17) return lang;
  return 1;  // English
}
u32 XamGetCountry_entry() {
  uint32_t country = REXCVAR_GET(user_country);
  if (country >= 1 && country <= 111) return country;
  return 103;  // US
}

u32 XamGetOnlineCountryFromLocale_entry(u32 id) {
  return xeXamGetOnlineCountryFromLocale(id);
}

u32 XamGetOnlineCountryString_entry(u32 id, u32 buffer_length, mapped_wstring buffer) {
  // (Hunt v1.4.6, ronda 3, A3-R3-09.) buffer was never checked:
  // store_and_swap writes through it unconditionally, so a NULL
  // buffer with a plausible length SIGSEGVd the host.
  if (!buffer) {
    return X_E_INVALIDARG;
  }
  if (buffer_length >= 0x80000000u) {
    return X_E_INVALIDARG;
  }

  if (id > 255) return X_E_NOTFOUND;
  auto str = xeXamGetOnlineCountryString(static_cast<uint8_t>(id));
  if (!str) {
    return X_E_NOTFOUND;
  }

  const auto value = std::u16string(str);
  if (value.size() + 1 > buffer_length) {
    return X_HRESULT_FROM_WIN32(X_ERROR_INSUFFICIENT_BUFFER);
  }

  // (Hunt v1.4.6, ronda 8, A3-R8-06.) The buffer is written below
  // ((value.size() + 1) u16, NUL included); validate the range
  // before the first store.
  if (!GuestRangeWritable(buffer.guest_address(),
                          (value.size() + 1) * sizeof(char16_t))) {
    return X_E_INVALIDARG;
  }

  memory::store_and_swap<std::u16string>(buffer, value);
  static_cast<char16_t*>(buffer)[value.size()] = 0;
  return X_E_SUCCESS;
}

u32 XamGetCountryString_entry(u32 id, u32 buffer_length, mapped_wstring buffer) {
  // (Hunt v1.4.6, ronda 3, A3-R3-09.) See XamGetOnlineCountryString.
  if (!buffer) {
    return X_E_INVALIDARG;
  }
  if (buffer_length >= 0x80000000u) {
    return X_E_INVALIDARG;
  }

  if (id > 255) return X_E_NOTFOUND;
  auto str = xeXamGetCountryString(static_cast<uint8_t>(id));
  if (!str) {
    return X_E_NOTFOUND;
  }

  const auto value = std::u16string(str);
  if (value.size() + 1 > buffer_length) {
    return X_HRESULT_FROM_WIN32(X_ERROR_INSUFFICIENT_BUFFER);
  }

  // (Hunt v1.4.6, ronda 8, A3-R8-06.) The buffer is written below
  // ((value.size() + 1) u16, NUL included); validate the range
  // before the first store.
  if (!GuestRangeWritable(buffer.guest_address(),
                          (value.size() + 1) * sizeof(char16_t))) {
    return X_E_INVALIDARG;
  }

  memory::store_and_swap<std::u16string>(buffer, value);
  static_cast<char16_t*>(buffer)[value.size()] = 0;
  return X_E_SUCCESS;
}

u32 XamGetLanguageString_entry(u32 id, u32 buffer_length, mapped_wstring buffer) {
  // (Hunt v1.4.6, ronda 3, A3-R3-09.) See XamGetOnlineCountryString.
  if (!buffer) {
    return X_E_INVALIDARG;
  }
  if (buffer_length >= 0x80000000u) {
    return X_E_INVALIDARG;
  }

  if (id > 255) return X_E_NOTFOUND;
  auto str = xeXamGetLanguageString(static_cast<uint8_t>(id));
  if (!str) {
    return X_E_NOTFOUND;
  }

  const auto value = std::u16string(str);
  if (value.size() + 1 > buffer_length) {
    return X_HRESULT_FROM_WIN32(X_ERROR_INSUFFICIENT_BUFFER);
  }

  // (Hunt v1.4.6, ronda 8, A3-R8-06.) The buffer is written below
  // ((value.size() + 1) u16, NUL included); validate the range
  // before the first store.
  if (!GuestRangeWritable(buffer.guest_address(),
                          (value.size() + 1) * sizeof(char16_t))) {
    return X_E_INVALIDARG;
  }

  memory::store_and_swap<std::u16string>(buffer, value);
  static_cast<char16_t*>(buffer)[value.size()] = 0;
  return X_E_SUCCESS;
}

u32 XamGetLanguageLocaleString_entry(u32 language_id, u32 locale_id, u32 buffer_length,
                                     mapped_wstring buffer) {
  // (Hunt v1.4.6, ronda 3, A3-R3-09.) See XamGetOnlineCountryString.
  if (!buffer) {
    return X_E_INVALIDARG;
  }
  if (buffer_length >= 0x80000000u) {
    return X_E_INVALIDARG;
  }

  auto language_str = xeXamGetLanguageString(static_cast<uint8_t>(language_id));
  if (!language_str) {
    return X_E_NOTFOUND;
  }

  auto locale_str = xeXamGetLocaleString(static_cast<uint8_t>(locale_id));
  if (!locale_str) {
    return X_E_NOTFOUND;
  }

  const auto value = std::u16string(language_str) + u"-" + std::u16string(locale_str);
  if (value.size() + 1 > buffer_length) {
    return X_HRESULT_FROM_WIN32(X_ERROR_INSUFFICIENT_BUFFER);
  }

  // (Hunt v1.4.6, ronda 8, A3-R8-06.) The buffer is written below
  // ((value.size() + 1) u16, NUL included); validate the range
  // before the first store.
  if (!GuestRangeWritable(buffer.guest_address(),
                          (value.size() + 1) * sizeof(char16_t))) {
    return X_E_INVALIDARG;
  }

  memory::store_and_swap<std::u16string>(buffer, value);
  static_cast<char16_t*>(buffer)[value.size()] = 0;
  return X_E_SUCCESS;
}

u32 XamGetOnlineLanguageAndCountryString_entry(u32 language_id, u32 country_id, u32 buffer_length,
                                               mapped_wstring buffer) {
  // (Hunt v1.4.6, ronda 3, A3-R3-09.) See XamGetOnlineCountryString.
  if (!buffer) {
    return X_E_INVALIDARG;
  }
  if (buffer_length >= 0x80000000u) {
    return X_E_INVALIDARG;
  }

  auto language_str = xeXamGetOnlineLanguageString(static_cast<uint8_t>(language_id));
  if (!language_str) {
    return X_E_NOTFOUND;
  }

  auto country_str = xeXamGetOnlineCountryString(static_cast<uint8_t>(country_id));
  if (!country_str) {
    return X_E_NOTFOUND;
  }

  const auto value = std::u16string(language_str) + u"-" + std::u16string(country_str);
  if (value.size() + 1 > buffer_length) {
    return X_HRESULT_FROM_WIN32(X_ERROR_INSUFFICIENT_BUFFER);
  }

  // (Hunt v1.4.6, ronda 8, A3-R8-06.) The buffer is written below
  // ((value.size() + 1) u16, NUL included); validate the range
  // before the first store.
  if (!GuestRangeWritable(buffer.guest_address(),
                          (value.size() + 1) * sizeof(char16_t))) {
    return X_E_INVALIDARG;
  }

  memory::store_and_swap<std::u16string>(buffer, value);
  static_cast<char16_t*>(buffer)[value.size()] = 0;
  return X_E_SUCCESS;
}

u32 XamGetLocaleString_entry(u32 id, u32 buffer_length, mapped_wstring buffer) {
  // (Hunt v1.4.6, ronda 3, A3-R3-09.) See XamGetOnlineCountryString.
  if (!buffer) {
    return X_E_INVALIDARG;
  }
  if (buffer_length >= 0x80000000u) {
    return X_E_INVALIDARG;
  }

  if (id > 255) return X_E_NOTFOUND;
  auto str = xeXamGetLocaleString(static_cast<uint8_t>(id));
  if (!str) {
    return X_E_NOTFOUND;
  }

  const auto value = std::u16string(str);
  if (value.size() + 1 > buffer_length) {
    return X_HRESULT_FROM_WIN32(X_ERROR_INSUFFICIENT_BUFFER);
  }

  // (Hunt v1.4.6, ronda 8, A3-R8-06.) The buffer is written below
  // ((value.size() + 1) u16, NUL included); validate the range
  // before the first store.
  if (!GuestRangeWritable(buffer.guest_address(),
                          (value.size() + 1) * sizeof(char16_t))) {
    return X_E_INVALIDARG;
  }

  memory::store_and_swap<std::u16string>(buffer, value);
  static_cast<char16_t*>(buffer)[value.size()] = 0;
  return X_E_SUCCESS;
}

u32 XamGetLocaleFromOnlineCountry_entry(u32 id) {
  return id > 255 ? 0 : xeXamGetLocaleFromOnlineCountry(static_cast<uint8_t>(id));
}

u32 XamGetLanguageFromOnlineLanguage_entry(u32 id) {
  return id > 255 ? 0 : xeXamGetLanguageFromOnlineLanguage(static_cast<uint8_t>(id));
}

u32 XamGetOnlineLanguageString_entry(u32 id, u32 buffer_length, mapped_wstring buffer) {
  // (Hunt v1.4.6, ronda 3, A3-R3-09.) See XamGetOnlineCountryString.
  if (!buffer) {
    return X_E_INVALIDARG;
  }
  if (buffer_length >= 0x80000000u) {
    return X_E_INVALIDARG;
  }

  if (id > 255) return X_E_NOTFOUND;
  auto str = xeXamGetOnlineLanguageString(static_cast<uint8_t>(id));
  if (!str) {
    return X_E_NOTFOUND;
  }

  const auto value = std::u16string(str);
  if (value.size() + 1 > buffer_length) {
    return X_HRESULT_FROM_WIN32(X_ERROR_INSUFFICIENT_BUFFER);
  }

  // (Hunt v1.4.6, ronda 8, A3-R8-06.) The buffer is written below
  // ((value.size() + 1) u16, NUL included); validate the range
  // before the first store.
  if (!GuestRangeWritable(buffer.guest_address(),
                          (value.size() + 1) * sizeof(char16_t))) {
    return X_E_INVALIDARG;
  }

  memory::store_and_swap<std::u16string>(buffer, value);
  static_cast<char16_t*>(buffer)[value.size()] = 0;
  return X_E_SUCCESS;
}

u32 XamGetCountryFromOnlineCountry_entry(u32 id) {
  return id > 255 ? 0 : xeXamGetCountryFromOnlineCountry(static_cast<uint8_t>(id));
}

u32 XamGetLocaleEx_entry(u32 max_country_id, u32 max_locale_id) {
  return xeXamGetLocaleEx(static_cast<uint8_t>(std::min<u32>(max_country_id, 255)),
                          static_cast<uint8_t>(std::min<u32>(max_locale_id, 255)));
}

}  // namespace xam
}  // namespace kernel
}  // namespace rex

REX_EXPORT(__imp__XamGetLocale, rex::kernel::xam::XamGetLocale_entry)
REX_EXPORT(__imp__XamGetOnlineCountryFromLocale,
           rex::kernel::xam::XamGetOnlineCountryFromLocale_entry)
REX_EXPORT(__imp__XamGetOnlineCountryString, rex::kernel::xam::XamGetOnlineCountryString_entry)
REX_EXPORT(__imp__XamGetCountryString, rex::kernel::xam::XamGetCountryString_entry)
REX_EXPORT(__imp__XamGetLanguageString, rex::kernel::xam::XamGetLanguageString_entry)
REX_EXPORT(__imp__XamGetLanguageLocaleString, rex::kernel::xam::XamGetLanguageLocaleString_entry)
REX_EXPORT(__imp__XamGetOnlineLanguageAndCountryString,
           rex::kernel::xam::XamGetOnlineLanguageAndCountryString_entry)
REX_EXPORT(__imp__XamGetLocaleString, rex::kernel::xam::XamGetLocaleString_entry)
REX_EXPORT(__imp__XamGetLocaleFromOnlineCountry,
           rex::kernel::xam::XamGetLocaleFromOnlineCountry_entry)
REX_EXPORT(__imp__XamGetLanguageFromOnlineLanguage,
           rex::kernel::xam::XamGetLanguageFromOnlineLanguage_entry)
REX_EXPORT(__imp__XamGetOnlineLanguageString, rex::kernel::xam::XamGetOnlineLanguageString_entry)
REX_EXPORT(__imp__XamGetCountryFromOnlineCountry,
           rex::kernel::xam::XamGetCountryFromOnlineCountry_entry)
REX_EXPORT(__imp__XamGetLocaleEx, rex::kernel::xam::XamGetLocaleEx_entry)

REX_EXPORT_STUB_RETURN(__imp__XamFormatCurrency, X_E_NOTFOUND);
REX_EXPORT_STUB_RETURN(__imp__XamFormatMessage, X_E_NOTFOUND);
REX_EXPORT_STUB_RETURN(__imp__XamFormatSystemDateString, X_E_NOTFOUND);
REX_EXPORT(__imp__XamGetCountry, rex::kernel::xam::XamGetCountry_entry)
REX_EXPORT_STUB_RETURN(__imp__XamGetCurrencyFormat, X_E_NOTFOUND);
REX_EXPORT(__imp__XamGetLanguage, rex::kernel::xam::XamGetLanguage_entry)
REX_EXPORT_STUB_RETURN(__imp__XamGetLanguageLocaleFallbackString, X_E_NOTFOUND);
REX_EXPORT_STUB_RETURN(__imp__XamGetLanguageTypeface, X_E_NOTFOUND);
REX_EXPORT_STUB_RETURN(__imp__XamGetLanguageTypefacePatch, X_E_NOTFOUND);
REX_EXPORT_STUB_RETURN(__imp__XamGetLocaleDateFormat, X_E_NOTFOUND);
REX_EXPORT_STUB_RETURN(__imp__XamGetLocaleTimeFormat, X_E_NOTFOUND);
REX_EXPORT_STUB_RETURN(__imp__XamGetOnlineCountryFeatures, X_E_NOTFOUND);
REX_EXPORT_STUB_RETURN(__imp__XamGetOnlineLanguageAndCountry, X_E_NOTFOUND);
REX_EXPORT_STUB_RETURN(__imp__XamGetStoreFront, X_E_NOTFOUND);
REX_EXPORT_STUB_RETURN(__imp__XamUniSortCmpString, X_E_NOTFOUND);
REX_EXPORT_STUB_RETURN(__imp__XamValidateCountry, X_E_NOTFOUND);
