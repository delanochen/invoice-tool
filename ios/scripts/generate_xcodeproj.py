#!/usr/bin/env python3
"""Generate ios/PPFieldAI.xcodeproj from the Swift sources in ios/PPFieldAI."""

from __future__ import annotations

import hashlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "PPFieldAI"
PROJECT = ROOT / "PPFieldAI.xcodeproj"


def uid(name: str) -> str:
    return hashlib.sha1(name.encode("utf-8")).hexdigest()[:24].upper()


def collect() -> tuple[list[Path], list[Path]]:
    swift = sorted(SRC.rglob("*.swift"))
    resources = []
    for path in [
        SRC / "Assets.xcassets",
        SRC / "PrivacyInfo.xcprivacy",
        SRC / "Resources" / "logo.svg",
        SRC / "Resources" / "field-logo-128.png",
        SRC / "Resources" / "field-i18n.js",
        SRC / "Resources" / "zh-Hans.lproj" / "Localizable.strings",
        SRC / "Resources" / "en.lproj" / "Localizable.strings",
        SRC / "Resources" / "es.lproj" / "Localizable.strings",
        SRC / "Resources" / "zh-Hans.lproj" / "InfoPlist.strings",
        SRC / "Resources" / "en.lproj" / "InfoPlist.strings",
        SRC / "Resources" / "es.lproj" / "InfoPlist.strings",
    ]:
        if path.exists():
            resources.append(path)
    return swift, resources


def rel(path: Path) -> str:
    return path.relative_to(ROOT).as_posix()


def main() -> None:
    swift, resources = collect()
    PROJECT.mkdir(exist_ok=True)
    (PROJECT / "project.xcworkspace").mkdir(exist_ok=True)
    (PROJECT / "xcshareddata" / "xcschemes").mkdir(parents=True, exist_ok=True)

    project_id = uid("project")
    target_id = uid("target")
    sources_phase = uid("sources")
    resources_phase = uid("resources")
    frameworks_phase = uid("frameworks")
    sqlite_ref = uid("sqlite-ref")
    sqlite_build = uid("sqlite-build")
    product_id = uid("product")
    main_group = uid("main-group")
    products_group = uid("products")
    src_group = uid("src-group")
    project_configs = uid("project-configs")
    target_configs = uid("target-configs")
    project_debug = uid("project-debug")
    project_release = uid("project-release")
    target_debug = uid("target-debug")
    target_release = uid("target-release")

    file_refs = {}
    build_files = {}
    for path in swift + resources + [SRC / "Info.plist", SRC / "PPFieldAI.entitlements"]:
        file_refs[path] = uid("ref:" + rel(path))
        build_files[path] = uid("build:" + rel(path))

    objects = []

    objects.append(f"""
		{product_id} /* PPFieldAI.app */ = {{isa = PBXFileReference; explicitFileType = wrapper.application; includeInIndex = 0; path = PPFieldAI.app; sourceTree = BUILT_PRODUCTS_DIR; }};""")

    for path, ref in file_refs.items():
        last = path.name
        if path.suffix == ".swift":
            ftype = "sourcecode.swift"
        elif path.suffix == ".plist" or path.name.endswith(".plist"):
            ftype = "text.plist.xml"
        elif path.name == "PrivacyInfo.xcprivacy":
            ftype = "text.xml"
        elif path.suffix == ".entitlements":
            ftype = "text.plist.entitlements"
        elif path.name == "Assets.xcassets":
            ftype = "folder.assetcatalog"
        elif path.suffix == ".svg":
            ftype = "text.xml"
        elif path.suffix == ".strings":
            ftype = "text.plist.strings"
        else:
            ftype = "text"
        objects.append(
            f'\t\t{ref} /* {last} */ = {{isa = PBXFileReference; lastKnownFileType = {ftype}; path = {rel(path)}; sourceTree = SOURCE_ROOT; }};'
        )

    for path in swift:
        objects.append(
            f'\t\t{build_files[path]} /* {path.name} in Sources */ = {{isa = PBXBuildFile; fileRef = {file_refs[path]} /* {path.name} */; }};'
        )
    for path in resources:
        objects.append(
            f'\t\t{build_files[path]} /* {path.name} in Resources */ = {{isa = PBXBuildFile; fileRef = {file_refs[path]} /* {path.name} */; }};'
        )

    source_children = ",\n".join(f"\t\t\t\t{build_files[path]} /* {path.name} in Sources */" for path in swift)
    objects.append(f"""
		{sources_phase} /* Sources */ = {{
			isa = PBXSourcesBuildPhase;
			buildActionMask = 2147483647;
			files = (
{source_children}
			);
			runOnlyForDeploymentPostprocessing = 0;
		}};""")

    resource_children = ",\n".join(f"\t\t\t\t{build_files[path]} /* {path.name} in Resources */" for path in resources)
    objects.append(f"""
		{resources_phase} /* Resources */ = {{
			isa = PBXResourcesBuildPhase;
			buildActionMask = 2147483647;
			files = (
{resource_children}
			);
			runOnlyForDeploymentPostprocessing = 0;
		}};""")

    objects.append(
        f'\t\t{sqlite_ref} /* libsqlite3.tbd */ = {{isa = PBXFileReference; lastKnownFileType = "sourcecode.text-based-dylib-definition"; name = libsqlite3.tbd; path = usr/lib/libsqlite3.tbd; sourceTree = SDKROOT; }};'
    )
    objects.append(
        f'\t\t{sqlite_build} /* libsqlite3.tbd in Frameworks */ = {{isa = PBXBuildFile; fileRef = {sqlite_ref} /* libsqlite3.tbd */; }};'
    )
    objects.append(f"""
		{frameworks_phase} /* Frameworks */ = {{
			isa = PBXFrameworksBuildPhase;
			buildActionMask = 2147483647;
			files = (
				{sqlite_build} /* libsqlite3.tbd in Frameworks */,
			);
			runOnlyForDeploymentPostprocessing = 0;
		}};""")

    src_children = ",\n".join(f"\t\t\t\t{file_refs[path]} /* {path.name} */" for path in list(file_refs))
    objects.append(f"""
		{src_group} /* PPFieldAI */ = {{
			isa = PBXGroup;
			children = (
{src_children}
			);
			name = PPFieldAI;
			sourceTree = "<group>";
		}};""")
    objects.append(f"""
		{products_group} /* Products */ = {{
			isa = PBXGroup;
			children = (
				{product_id} /* PPFieldAI.app */,
			);
			name = Products;
			sourceTree = "<group>";
		}};""")
    objects.append(f"""
		{main_group} = {{
			isa = PBXGroup;
			children = (
				{src_group} /* PPFieldAI */,
				{products_group} /* Products */,
			);
			sourceTree = "<group>";
		}};""")

    objects.append(f"""
		{target_id} /* PPFieldAI */ = {{
			isa = PBXNativeTarget;
			buildConfigurationList = {target_configs} /* Build configuration list for PBXNativeTarget "PPFieldAI" */;
			buildPhases = (
				{sources_phase} /* Sources */,
				{frameworks_phase} /* Frameworks */,
				{resources_phase} /* Resources */,
			);
			buildRules = (
			);
			dependencies = (
			);
			name = PPFieldAI;
			productName = PPFieldAI;
			productReference = {product_id} /* PPFieldAI.app */;
			productType = "com.apple.product-type.application";
		}};""")

    objects.append(f"""
		{project_id} /* Project object */ = {{
			isa = PBXProject;
			attributes = {{
				BuildIndependentTargetsInParallel = 1;
				LastSwiftUpdateCheck = 1500;
				LastUpgradeCheck = 1500;
				TargetAttributes = {{
					{target_id} = {{
						CreatedOnToolsVersion = 15.0;
					}};
				}};
			}};
			buildConfigurationList = {project_configs} /* Build configuration list for PBXProject "PPFieldAI" */;
			compatibilityVersion = "Xcode 14.0";
			developmentRegion = "zh-Hans";
			hasScannedForEncodings = 0;
			knownRegions = (
				en,
				"zh-Hans",
				es,
				Base,
			);
			mainGroup = {main_group};
			productRefGroup = {products_group} /* Products */;
			projectDirPath = "";
			projectRoot = "";
			targets = (
				{target_id} /* PPFieldAI */,
			);
		}};""")

    common_target = """
				ASSETCATALOG_COMPILER_APPICON_NAME = AppIcon;
				CODE_SIGN_ENTITLEMENTS = PPFieldAI/PPFieldAI.entitlements;
				CODE_SIGN_STYLE = Automatic;
				CURRENT_PROJECT_VERSION = 13;
				DEVELOPMENT_TEAM = GSG66467ML;
				GENERATE_INFOPLIST_FILE = NO;
				INFOPLIST_FILE = PPFieldAI/Info.plist;
				IPHONEOS_DEPLOYMENT_TARGET = 16.0;
				LD_RUNPATH_SEARCH_PATHS = "$(inherited) @executable_path/Frameworks";
				MARKETING_VERSION = 1.0;
				PRODUCT_BUNDLE_IDENTIFIER = com.prasinospower.fieldai;
				PRODUCT_NAME = "PP Field AI";
				SDKROOT = iphoneos;
				SUPPORTED_PLATFORMS = "iphoneos iphonesimulator";
				SWIFT_EMIT_LOC_STRINGS = YES;
				SWIFT_VERSION = 5.9;
				TARGETED_DEVICE_FAMILY = "1,2";
"""
    objects.append(f"""
		{target_debug} /* Debug */ = {{
			isa = XCBuildConfiguration;
			buildSettings = {{{common_target}
				SWIFT_OPTIMIZATION_LEVEL = "-Onone";
			}};
			name = Debug;
		}};""")
    objects.append(f"""
		{target_release} /* Release */ = {{
			isa = XCBuildConfiguration;
			buildSettings = {{{common_target}
				SWIFT_COMPILATION_MODE = wholemodule;
			}};
			name = Release;
		}};""")
    objects.append(f"""
		{project_debug} /* Debug */ = {{
			isa = XCBuildConfiguration;
			buildSettings = {{
				ALWAYS_SEARCH_USER_PATHS = NO;
				CLANG_ENABLE_MODULES = YES;
				COPY_PHASE_STRIP = NO;
				DEBUG_INFORMATION_FORMAT = dwarf;
				ENABLE_TESTABILITY = YES;
				GCC_DYNAMIC_NO_PIC = NO;
				IPHONEOS_DEPLOYMENT_TARGET = 16.0;
				ONLY_ACTIVE_ARCH = YES;
				SDKROOT = iphoneos;
				SWIFT_ACTIVE_COMPILATION_CONDITIONS = DEBUG;
				SWIFT_OPTIMIZATION_LEVEL = "-Onone";
			}};
			name = Debug;
		}};""")
    objects.append(f"""
		{project_release} /* Release */ = {{
			isa = XCBuildConfiguration;
			buildSettings = {{
				ALWAYS_SEARCH_USER_PATHS = NO;
				CLANG_ENABLE_MODULES = YES;
				COPY_PHASE_STRIP = NO;
				DEBUG_INFORMATION_FORMAT = "dwarf-with-dsym";
				IPHONEOS_DEPLOYMENT_TARGET = 16.0;
				SDKROOT = iphoneos;
				SWIFT_COMPILATION_MODE = wholemodule;
				VALIDATE_PRODUCT = YES;
			}};
			name = Release;
		}};""")
    objects.append(f"""
		{project_configs} /* Build configuration list for PBXProject "PPFieldAI" */ = {{
			isa = XCConfigurationList;
			buildConfigurations = (
				{project_debug} /* Debug */,
				{project_release} /* Release */,
			);
			defaultConfigurationIsVisible = 0;
			defaultConfigurationName = Release;
		}};""")
    objects.append(f"""
		{target_configs} /* Build configuration list for PBXNativeTarget "PPFieldAI" */ = {{
			isa = XCConfigurationList;
			buildConfigurations = (
				{target_debug} /* Debug */,
				{target_release} /* Release */,
			);
			defaultConfigurationIsVisible = 0;
			defaultConfigurationName = Release;
		}};""")

    pbx = "// !$*UTF8*$!\n{\n\tarchiveVersion = 1;\n\tclasses = {\n\t};\n\tobjectVersion = 56;\n\tobjects = {\n"
    pbx += "\n".join(objects)
    pbx += f"\n\t}};\n\trootObject = {project_id} /* Project object */;\n}}\n"
    (PROJECT / "project.pbxproj").write_text(pbx, encoding="utf-8")
    (PROJECT / "project.xcworkspace" / "contents.xcworkspacedata").write_text(
        """<?xml version="1.0" encoding="UTF-8"?>
<Workspace
   version = "1.0">
   <FileRef
      location = "self:">
   </FileRef>
</Workspace>
""",
        encoding="utf-8",
    )
    (PROJECT / "xcshareddata" / "xcschemes" / "PPFieldAI.xcscheme").write_text(
        f"""<?xml version="1.0" encoding="UTF-8"?>
<Scheme
   LastUpgradeVersion = "1500"
   version = "1.7">
   <BuildAction
      parallelizeBuildables = "YES"
      buildImplicitDependencies = "YES">
      <BuildActionEntries>
         <BuildActionEntry
            buildForTesting = "YES"
            buildForRunning = "YES"
            buildForProfiling = "YES"
            buildForArchiving = "YES"
            buildForAnalyzing = "YES">
            <BuildableReference
               BuildableIdentifier = "primary"
               BlueprintIdentifier = "{target_id}"
               BuildableName = "PPFieldAI.app"
               BlueprintName = "PPFieldAI"
               ReferencedContainer = "container:PPFieldAI.xcodeproj">
            </BuildableReference>
         </BuildActionEntry>
      </BuildActionEntries>
   </BuildAction>
   <LaunchAction
      buildConfiguration = "Debug"
      selectedDebuggerIdentifier = "Xcode.DebuggerFoundation.Debugger.LLDB"
      selectedLauncherIdentifier = "Xcode.DebuggerFoundation.Launcher.LLDB"
      launchStyle = "0"
      useCustomWorkingDirectory = "NO"
      ignoresPersistentStateOnLaunch = "NO"
      debugDocumentVersioning = "YES"
      debugServiceExtension = "internal"
      allowLocationSimulation = "YES">
      <BuildableReference
         BuildableIdentifier = "primary"
         BlueprintIdentifier = "{target_id}"
         BuildableName = "PPFieldAI.app"
         BlueprintName = "PPFieldAI"
         ReferencedContainer = "container:PPFieldAI.xcodeproj">
      </BuildableReference>
   </LaunchAction>
</Scheme>
""",
        encoding="utf-8",
    )
    print(f"generated {PROJECT} with {len(swift)} Swift files")


if __name__ == "__main__":
    main()
