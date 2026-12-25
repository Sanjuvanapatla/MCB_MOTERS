# Components and use

ShiftPin includes its own store illustration, check-mark pin and launch artwork in `client/assets`, `client/web` and the native platform projects. No other store's branding, data or internal systems were used.

## Runtime

- [Flutter](https://github.com/flutter/flutter/blob/master/LICENSE) builds the shared Dart client. Exact Dart dependencies are in [pubspec.lock](../client/pubspec.lock). The compiled web builds include Flutter's generated `assets/NOTICES`. The Android Gradle wrapper and build tools follow the [Gradle license](https://github.com/gradle/gradle/blob/master/LICENSE).
- [DM Sans](https://github.com/google/fonts/tree/main/ofl/dmsans) is bundled as a local variable font under the [SIL Open Font License](../client/assets/OFL.txt). The web build also includes the Flutter engine's fallback and icon fonts.
- The server uses Python, FastAPI, SQLite and the dependencies in [the production requirements](../requirements-production.txt) and [Linux lock](../deploy/requirements-linux.lock). Review third-party licenses and generate platform-specific notices for signed releases, including transitive dependencies.
- The Android build uses [Amplify UI Android](https://github.com/aws-amplify/amplify-ui-android) and [Google Play Integrity](https://developer.android.com/google/play/integrity). The iPhone project references [Amplify UI Swift Liveness](https://github.com/aws-amplify/amplify-ui-swift-liveness) and [Amplify Swift](https://github.com/aws-amplify/amplify-swift). Production use requires approved service configurations. The server includes [Apple's public App Attestation root](https://www.apple.com/certificateauthority/Apple_App_Attestation_Root_CA.pem) for chain validation.

## Recognition models

Both ONNX files are unmodified from [OpenCV Zoo revision 48b10fa](https://github.com/opencv/opencv_zoo/tree/48b10fa505aeb51fbd127fc60a5c660040e823b7). Model hashes are checked at runtime. Their full license texts are in `models`.

| File | Source and license |
| --- | --- |
| `face_detection_yunet_2023mar.onnx` | [YuNet](https://github.com/opencv/opencv_zoo/tree/48b10fa505aeb51fbd127fc60a5c660040e823b7/models/face_detection_yunet) · [MIT](../models/face_detection_yunet-LICENSE.txt) |
| `face_recognition_sface_2021dec.onnx` | [SFace](https://github.com/opencv/opencv_zoo/tree/48b10fa505aeb51fbd127fc60a5c660040e823b7/models/face_recognition_sface) · [Apache 2.0](../models/face_recognition_sface-LICENSE.txt) |

See [OpenCV's guide](https://docs.opencv.org/4.x/d0/dd4/tutorial_dnn_face.html) for detection, alignment and feature comparison. The trial uses frontal and turn thresholds of 0.47 and 0.38. Production has its own configurable frontal threshold and separately requires the provider result. These initial choices require calibration for the intended use.

## Optional validation inputs

- The [OpenCV tracking sample](https://github.com/opencv/opencv_extra/tree/4.x/testdata/cv/tracking) provides one subject in several poses. Its [dataset README](https://github.com/opencv/opencv_extra/blob/4.x/testdata/cv/tracking/README.md) credits Wu, Lim and Yang, *Online Object Tracking: A Benchmark*, CVPR 2013.
- A [public-domain NASA image distributed in scikit-image](https://scikit-image.org/docs/stable/api/skimage.data.html#skimage.data.astronaut) provides a separate subject.
- The [Apple validation example](https://developer.apple.com/documentation/devicecheck/attestation-object-validation-guide) is a historical interoperability fixture. Its date and environment are handled solely inside the test.

The optional samples are fetched by the testing utilities and checked against digests. The ZIP and server image exclude them, along with test database contents and installed toolchains.
