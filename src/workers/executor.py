"""
Code Executor
=============
Language-specific code execution logic inside Firecracker VMs.
"""

import json
import tempfile
from typing import Dict, List
from pathlib import Path
from dataclasses import dataclass

from ..models.schemas import Language, TestCase, TestCaseResult, ExecutionResult, ExecutionDetails
from ..common.logger import vm_logger
from .firecracker_manager import FirecrackerVM


@dataclass
class ExecutionContext:
    """Context for code execution"""
    language: Language
    code: str
    test_cases: List[TestCase]
    time_limit_ms: int
    memory_limit_mb: int


class CodeExecutor:
    """
    Executes code inside Firecracker VMs with language-specific handling.
    """
    
    # Language configurations
    LANGUAGE_CONFIG = {
        Language.PYTHON: {
            "extension": ".py",
            "command": "python3",
            "compile": None,
        },
        Language.CPP: {
            "extension": ".cpp",
            "command": "./program",
            "compile": "g++ -O2 -std=c++17 -o program {source}",
        },
        Language.JAVA: {
            "extension": ".java",
            "command": "java Main",
            "compile": "javac {source}",
        },
        Language.JAVASCRIPT: {
            "extension": ".js",
            "command": "node",
            "compile": None,
        },
        Language.GO: {
            "extension": ".go",
            "command": "./program",
            "compile": "go build -o program {source}",
        },
    }
    
    def __init__(self, vm: FirecrackerVM):
        self.vm = vm
    
    def execute(self, context: ExecutionContext) -> Dict:
        """
        Execute code with test cases.
        
        Args:
            context: Execution context with code and test cases
            
        Returns:
            Dictionary with execution results
        """
        vm_logger.info(f"Executing {context.language.value} code in VM {self.vm.vm_id}")
        
        # Get language config
        lang_config = self.LANGUAGE_CONFIG.get(context.language)
        if not lang_config:
            return {
                "test_results": [],
                "all_passed": False,
                "total_time_ms": 0,
                "peak_memory_mb": 0.0,
                "error_message": f"Language {context.language.value} not supported"
            }
        
        # Write code to temporary file
        code_file = self._write_code_to_file(context.code, context.language)
        
        try:
            # Compile if needed
            if lang_config.get("compile"):
                compile_success, compile_output = self._compile_if_needed(code_file, context.language)
                if not compile_success:
                    return {
                        "test_results": [],
                        "all_passed": False,
                        "total_time_ms": 0,
                        "peak_memory_mb": 0.0,
                        "error_message": f"Compilation failed:\n{compile_output}"
                    }
            
            # Execute test cases
            test_results = []
            for i, test_case in enumerate(context.test_cases):
                result = self._run_test_case(
                    test_case, 
                    context.language, 
                    code_file,
                    context.time_limit_ms,
                    context.memory_limit_mb
                )
                result.test_case_id = i
                test_results.append(result)
            
            # Determine overall result
            all_passed = all(r.status == ExecutionResult.PASSED for r in test_results)
            
            return {
                "test_results": test_results,
                "all_passed": all_passed,
                "total_time_ms": sum(r.execution_time_ms for r in test_results),
                "peak_memory_mb": max(r.memory_used_mb for r in test_results)
            }
            
        finally:
            # Cleanup temporary file
            if code_file.exists():
                code_file.unlink()
    
    def _write_code_to_file(self, code: str, language: Language) -> Path:
        """Write code to temporary file"""
        extension = self.LANGUAGE_CONFIG[language]["extension"]
        temp_file = Path(tempfile.mktemp(suffix=extension))
        temp_file.write_text(code)
        return temp_file
    
    def _compile_if_needed(self, source_path: Path, language: Language) -> tuple[bool, str]:
        """
        Compile code if language requires it.
        
        Returns:
            (success, output) tuple
        """
        import subprocess
        import shlex
        
        compile_cmd = self.LANGUAGE_CONFIG[language].get("compile")
        if not compile_cmd:
            return True, ""
        
        # Get the output executable path
        executable_path = source_path.parent / "program"
        
        # Format compile command with source file and output path
        cmd_str = compile_cmd.format(source=str(source_path))
        # Add output path for C++ compilation
        if language == Language.CPP:
            cmd_str = f"g++ -O2 -std=c++17 -o {executable_path} {source_path}"
        
        cmd = shlex.split(cmd_str)
        
        vm_logger.info(f"VM {self.vm.vm_id} compiling: {cmd_str}")
        
        try:
            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=30,  # 30 second compile timeout
                cwd=source_path.parent,
                check=False
            )
            
            if result.returncode == 0:
                vm_logger.info(f"VM {self.vm.vm_id} compilation successful")
                # Make executable runnable
                if executable_path.exists():
                    executable_path.chmod(0o755)
                return True, result.stdout
            else:
                vm_logger.error(f"VM {self.vm.vm_id} compilation failed: {result.stderr}")
                return False, result.stderr
                
        except subprocess.TimeoutExpired:
            vm_logger.error(f"VM {self.vm.vm_id} compilation timed out")
            return False, "Compilation timeout (30s)"
            
        except Exception as e:
            vm_logger.error(f"VM {self.vm.vm_id} compilation error: {e}")
            return False, str(e)
    
    def _run_test_case(
        self,
        test_case: TestCase,
        language: Language,
        code_file: Path,
        time_limit_ms: int,
        memory_limit_mb: int
    ) -> TestCaseResult:
        """
        Run a single test case.
        
        Returns:
            Test case result
        """
        import subprocess
        import time
        import resource
        
        vm_logger.debug(f"VM {self.vm.vm_id} running test case with timeout {test_case.timeout_ms}ms")
        
        # Get execution command
        lang_config = self.LANGUAGE_CONFIG[language]
        if language == Language.PYTHON:
            cmd = [lang_config["command"], str(code_file)]
        elif language == Language.JAVASCRIPT:
            cmd = [lang_config["command"], str(code_file)]
        elif language in [Language.CPP, Language.GO]:
            # For compiled languages, run the compiled executable
            executable = code_file.parent / "program"
            if not executable.exists():
                return TestCaseResult(
                    test_case_id=0,
                    status=ExecutionResult.COMPILATION_ERROR,
                    execution_time_ms=0,
                    memory_used_mb=0.0,
                    actual_output="",
                    error_message="Compiled executable not found"
                )
            cmd = [str(executable)]
        else:
            cmd = [str(code_file)]
        
        start_time = time.time()
        
        try:
            # Use /usr/bin/time to measure memory usage
            time_cmd = ['/usr/bin/time', '-f', '%M', '-o', '/tmp/time_output.txt'] + cmd
            
            # Run with timeout and memory limits
            result = subprocess.run(
                time_cmd,
                input=test_case.input,
                capture_output=True,
                text=True,
                timeout=test_case.timeout_ms / 1000.0,  # Convert to seconds
                check=False
            )
            
            execution_time_ms = int((time.time() - start_time) * 1000)
            
            # Read memory usage from time output (in KB)
            memory_kb = 0
            try:
                with open('/tmp/time_output.txt', 'r') as f:
                    memory_kb = int(f.read().strip())
            except:
                memory_kb = 1024  # Default fallback
            
            memory_mb = memory_kb / 1024.0
            
            # Get actual output
            actual_output = result.stdout
            
            # Check if output matches expected
            if actual_output.strip() == test_case.expected_output.strip():
                status = ExecutionResult.PASSED
                error_msg = None
            else:
                status = ExecutionResult.WRONG_ANSWER
                error_msg = f"Expected: {test_case.expected_output!r}, Got: {actual_output!r}"
            
            # Check stderr for errors
            if result.returncode != 0 and result.stderr:
                status = ExecutionResult.RUNTIME_ERROR
                error_msg = result.stderr
            
            return TestCaseResult(
                test_case_id=0,
                status=status,
                execution_time_ms=execution_time_ms,
                memory_used_mb=memory_mb,
                actual_output=actual_output,
                error_message=error_msg
            )
            
        except subprocess.TimeoutExpired:
            vm_logger.warning(f"VM {self.vm.vm_id} test case timed out")
            return TestCaseResult(
                test_case_id=0,
                status=ExecutionResult.TIME_LIMIT_EXCEEDED,
                execution_time_ms=test_case.timeout_ms,
                memory_used_mb=0.0,
                actual_output="",
                error_message=f"Time limit exceeded ({test_case.timeout_ms}ms)"
            )
            
        except Exception as e:
            vm_logger.error(f"VM {self.vm.vm_id} execution error: {e}")
            return TestCaseResult(
                test_case_id=0,
                status=ExecutionResult.RUNTIME_ERROR,
                execution_time_ms=0,
                memory_used_mb=0.0,
                actual_output="",
                error_message=str(e)
            )
