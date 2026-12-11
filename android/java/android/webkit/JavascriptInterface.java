package android.webkit;

import java.lang.annotation.ElementType;
import java.lang.annotation.Retention;
import java.lang.annotation.RetentionPolicy;
import java.lang.annotation.Target;

/**
 * Compile-time stand-in: the build compiles against an old android.jar that predates this
 * annotation (API 17). On the device the system's own class is loaded first, so methods
 * marked with it are exposed to the page exactly as with the real SDK.
 */
@Retention(RetentionPolicy.RUNTIME)
@Target({ElementType.METHOD})
public @interface JavascriptInterface {
}
